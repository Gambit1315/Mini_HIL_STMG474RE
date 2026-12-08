"""Gemeinsame Hilfsfunktionen für die Hook-Skripte (nur Standardbibliothek)."""
import datetime as dt
import json
import os
import pathlib
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
AGENT = ROOT / ".agent"


def read_input() -> dict:
    """Hook-Eingabe von Claude Code (UTF-8-JSON) unabhängig vom Windows-Zeichensatz lesen."""
    try:
        raw = sys.stdin.buffer.read()
        return json.loads(raw.decode("utf-8", errors="replace")) if raw.strip() else {}
    except (json.JSONDecodeError, ValueError, AttributeError):
        return {}


def config() -> dict:
    p = ROOT / "config" / "agent-config.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_event(kind: str, **data) -> None:
    AGENT.mkdir(exist_ok=True)
    with (AGENT / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now(), "source": "hook", "kind": kind, **data}, ensure_ascii=False) + "\n")


def decide(event: str, decision: str, reason: str) -> None:
    """PreToolUse-Entscheidung (allow|deny|ask) als JSON ausgeben und beenden."""
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "permissionDecision": decision,
                                             "permissionDecisionReason": reason}}, ensure_ascii=True))
    sys.exit(0)


def protected_db() -> dict:
    """Sicherheitskonfiguration (config/protected-targets.json); {} wenn fehlend/ungültig."""
    p = ROOT / "config" / "protected-targets.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def hw_servers() -> dict:
    """Debugger-Server (→ Target) aus der geschützten Datei, Logic-Analyzer-Server aus agent-config."""
    db, hw = protected_db(), config().get("hardware", {})
    return {"debuggers": db.get("mcp_servers", {}),
            "analyzers": hw.get("logic_analyzer_mcp_servers", ["logic2"]),
            "dangerous": db.get("dangerous_ask_regex", ""),
            "flash_rx": hw.get("flash_tool_regex", "flash"),
            "capture_rx": hw.get("capture_tool_regex", "capture"),
            "ttl": float(hw.get("lock_ttl_seconds", 180))}


def server_of(tool: str):
    """mcp__<server>__<tool> → (server, tool); Servernamen dürfen '__' nicht enthalten."""
    if not tool.startswith("mcp__"):
        return None, tool
    rest = tool[5:]
    server, _, name = rest.partition("__")
    return server, name


def fail_closed(main, event: str = "PreToolUse") -> None:
    """Führt main() aus; jeder unerwartete Fehler im Schutz-Hook wird zur Ablehnung statt zum stillen Durchlassen."""
    try:
        main()
    except SystemExit:
        raise
    except BaseException as e:  # noqa: BLE001
        try:
            log_event("hook_crash", error=f"{type(e).__name__}: {e}")
        except Exception:  # noqa: BLE001
            pass
        decide(event, "deny", f"Schutz-Hook interner Fehler ({type(e).__name__}: {e}) - fail-closed abgelehnt. "
                              "Bitte melden; nicht umgehen.")
