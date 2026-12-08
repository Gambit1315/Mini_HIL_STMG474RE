"""Gemeinsame Hilfsfunktionen für die Hook-Skripte (nur Standardbibliothek)."""
import datetime as dt
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
AGENT = ROOT / ".agent"


def read_input() -> dict:
    try:
        return json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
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
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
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
