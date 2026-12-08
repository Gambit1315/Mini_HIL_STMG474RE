#!/usr/bin/env python3
"""PreToolUse-Hook: Schreibverbot für produktionsrelevante, irreversible Register/Bits/Bereiche
und Selbstschutz der Sicherheitskonfiguration.

Prüft: MCP-Debugger-Aufrufe (Adresse/Wert/Bits, Befehle, Flash-Images) · Bash (Programmer-CLIs,
Manipulation geschützter Dateien) · Edit/Write (geschützte Dateien, gesperrte Muster im Quellcode).
Fail-closed: fehlt oder ist die Sicherheitskonfiguration defekt, werden schreibende Hardwarezugriffe verweigert.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import ROOT, decide, fail_closed, log_event, protected_db, read_input, server_of  # noqa: E402

sys.path.insert(0, str(ROOT / "tools" / "safety"))
try:
    import protected_write_guard as pwg  # noqa: E402
except Exception:  # Modul fehlt/defekt → fail-closed weiter unten
    pwg = None

PROTECTED = ["config/protected-targets.json", "config/target-debug.json", "tools/safety", "tools/target_debug",
             ".claude/hooks", ".claude/settings.json",
             ".claude/settings.local.json", ".claude/agents", ".claude/skills/board-knowledge/SKILL.md",
             ".claude/skills/board-knowledge/references/stm32g474re.md",
             ".claude/skills/board-knowledge/references/spc584b.md"]
GLOBAL_PROTECTED_RE = re.compile(r"(\.claude/settings(\.local)?\.json|managed-settings\.json|/etc/claude-code|"
                                 r"ClaudeCode/managed|disableAllHooks|allowManagedHooksOnly|protected-targets\.json|"
                                 r"target-debug\.json|protected_write_guard|target_debug_mcp)", re.I)
FILE_WRITE_OPS = re.compile(r"(>|\btee\b|\bsed\s+-i|\bperl\s+-[a-z]*i|\bmv\b|\bcp\b|\brm\b|\bchmod\b|\bchown\b|"
                            r"\bchattr\b|\btruncate\b|\bdd\b|\bln\b|\binstall\b|\bgit\s+(checkout|restore|reset|rm|mv|"
                            r"apply|stash|clean)|\bpython3?\s+-c\b|\bnode\s+-e\b|\bperl\s+-e\b|\bawk\b.*-i|\bunlink\b|\bshred\b|"
                            r"\b(Set|Add|Out|Clear)-Content\b|\bOut-File\b|\b(Remove|Move|Copy|Rename|New)-Item\b|\bSet-ItemProperty\b|"
                            r"\b(del|erase|copy|move|ren|rename|attrib|icacls|takeown|xcopy|robocopy)\b|\[IO\.File\]::Write)", re.I)
DENY_HINT = (" → Schreibverbot (config/protected-targets.json). Nicht umgehen. Falls fachlich nötig: "
             "Eskalation E-SAFE; ein Mensch führt die Aktion selbst außerhalb des Agenten aus.")


def rel(path: str) -> str:
    if os.sep == "/":
        path = path.replace("\\", "/")  # Windows-Schreibweise auch unter POSIX auswerten
    p = os.path.abspath(path if os.path.isabs(path) else os.path.join(ROOT, path))
    try:
        r = os.path.relpath(p, ROOT)
    except ValueError:  # Windows: anderes Laufwerk → liegt sicher nicht im Projekt
        return p.replace(os.sep, "/")
    return r.replace(os.sep, "/")


def is_protected(path: str) -> bool:
    r = rel(path)
    if r.endswith("board-knowledge/references/learned.md"):
        return False
    return any(r == p or r.startswith(p.rstrip("/") + "/") for p in PROTECTED)


def finish(findings, context: str, agent: str) -> None:
    if not findings:
        sys.exit(0)
    w = pwg.worst(findings) if pwg else "deny"
    msgs = "; ".join(f["msg"] for f in findings[:6])
    log_event("protected_" + w, context=context[:120], agent_type=agent, findings=[f["msg"] for f in findings[:10]])
    if w == "deny":
        decide("PreToolUse", "deny", msgs + DENY_HINT)
    decide("PreToolUse", "ask", "Sicherheitsprüfung (Mensch bitte prüfen): " + msgs)


def main() -> None:
    d = read_input()
    tool, ti, agent = d.get("tool_name", ""), d.get("tool_input") or {}, d.get("agent_type") or "main"
    db = protected_db()
    healthy = bool(db.get("targets")) and pwg is not None

    # 1) Selbstschutz: Edit/Write auf geschützte Dateien, gesperrte Muster in neuem Quellcode
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        fp = ti.get("file_path") or ti.get("notebook_path") or ""
        content = " ".join(str(ti.get(k, "")) for k in ("new_string", "content", "new_source"))
        if fp and is_protected(fp):
            finish([{"policy": "deny", "msg": f"'{rel(fp)}' ist Teil der Sicherheitskonfiguration"}], tool, agent)
        if "disableAllHooks" in content or "allowManagedHooksOnly" in content:
            finish([{"policy": "deny", "msg": "Hooks dürfen nicht deaktiviert werden"}], tool, agent)
        if healthy and re.search(r"\.(c|h|s|S|cpp|hpp|ld|lds)$", fp):
            t = pwg.get_target(db)
            hits = []
            for sp in t.source_patterns:
                m = sp["rx"].search(content)
                if m and "PROTECTED-ACCESS-APPROVED" not in content:
                    hits.append({"policy": sp["policy"], "msg": f"{rel(fp)}: '{m.group(0)}' – {sp['reason']}"})
            finish([h for h in hits if h["policy"] == "deny"], tool, agent)
        sys.exit(0)

    # 2) Bash: geschützte Dateien, Hook-Abschaltung, direkte Programmer-/Debugger-CLIs
    if tool in ("Bash", "PowerShell"):
        cmd = ti.get("command", "").replace("\\", "/")  # Windows-Pfade vereinheitlichen
        touches = any(p in cmd for p in PROTECTED) or GLOBAL_PROTECTED_RE.search(cmd)
        if touches and (FILE_WRITE_OPS.search(cmd) or "disableAllHooks" in cmd):
            finish([{"policy": "deny", "msg": "Befehl verändert die Sicherheitskonfiguration oder Hooks"}], cmd, agent)
        cli = re.search(db.get("programmer_cli_regex", r"$^"), cmd) if db else re.search(r"openocd|STM32_Programmer|pyocd", cmd)
        if cli:
            if not healthy or not db.get("allow_programmer_cli_in_bash", False):
                finish([{"policy": "deny", "msg": f"Direkter Programmer-/Debugger-Aufruf '{cli.group(2) if cli.lastindex else cli.group(0)}' "
                                                  "per Bash ist gesperrt – Hardwarezugriff nur über die freigegebenen MCP-Server"}], cmd, agent)
            finish(pwg.analyze_call(pwg.get_target(db), tool.lower(), {"command": cmd}), cmd, agent)
        sys.exit(0)

    # 3) MCP-Aufrufe
    server, name = server_of(tool)
    if server is None:
        sys.exit(0)
    if server in db.get("non_target_mcp_servers", []):
        sys.exit(0)
    mapping = db.get("mcp_servers", {})
    if server in mapping:
        if not healthy:
            finish([{"policy": "deny", "msg": "Sicherheitskonfiguration fehlt oder ist defekt – Debuggerzugriff gesperrt"}], tool, agent)
        t = pwg.get_target(db, mapping[server])
        finish(pwg.analyze_call(t, name, ti), tool, agent)
    if not db:
        if pwg is None or pwg.WRITE_TOOL_RE.search(name):
            finish([{"policy": "deny", "msg": "Sicherheitskonfiguration config/protected-targets.json fehlt oder ist "
                                              "ungültig – schreibende MCP-Aufrufe gesperrt (fail-closed)"}], tool, agent)
        sys.exit(0)
    if pwg and pwg.WRITE_TOOL_RE.search(name):
        pol = db.get("unmapped_server_write_policy", "ask") if db else "deny"
        finish([{"policy": pol, "msg": f"MCP-Server '{server}' ist in protected-targets.json keinem Target zugeordnet"}], tool, agent)
    sys.exit(0)


if __name__ == "__main__":
    fail_closed(main)
