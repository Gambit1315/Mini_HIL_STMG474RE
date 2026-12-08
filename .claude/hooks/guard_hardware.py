#!/usr/bin/env python3
"""PreToolUse-Hook für Hardware-MCP-Tools: Gefährliche Aktionen → Nachfrage (ask); exklusiver Hardware-Lock.

Mit --release (SubagentStop): gibt den Lock frei, wenn er dem beendeten Subagenten gehört.
"""
import json
import re
import sys
import time

sys.path.insert(0, __import__("os").path.dirname(__file__))
from _common import AGENT, decide, fail_closed, hw_servers, log_event, read_input, server_of  # noqa: E402

LOCK = AGENT / "hw.lock"


def main() -> None:
    data = read_input()
    hw = hw_servers()
    owner = data.get("agent_id") or "main"

    if "--release" in sys.argv:
        try:
            lock = json.loads(LOCK.read_text(encoding="utf-8"))
            if lock.get("owner") == owner:
                LOCK.unlink()
        except (OSError, json.JSONDecodeError):
            pass
        sys.exit(0)

    tool = data.get("tool_name", "")
    server, _ = server_of(tool)
    if server not in set(hw["debuggers"]) | set(hw["analyzers"]):
        sys.exit(0)  # kein Hardware-Tool

    # 1) Gefährliche Aktionen (Tool-Name oder Argumente)
    danger = hw["dangerous"]
    haystack = tool + " " + json.dumps(data.get("tool_input", {}), ensure_ascii=False)
    if danger and re.search(danger, haystack, re.IGNORECASE):
        log_event("hw_dangerous_request", tool=tool, agent_type=data.get("agent_type", "main"))
        decide("PreToolUse", "ask",
               "Riskante, schwer rückgängig zu machende Hardware-Aktion (CLAUDE.md §4, E-SAFE). Nur nach ausdrücklicher Freigabe "
               "durch den Nutzer ausführen; sonst eskalieren mit workflow_state.py escalate --category E-SAFE.")

    # 2) Exklusiver Zugriff: nur ein Agent gleichzeitig
    ttl = hw["ttl"]
    nowt = time.time()
    try:
        lock = json.loads(LOCK.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        lock = {}
    if lock and lock.get("owner") != owner and nowt - float(lock.get("ts", 0)) < ttl:
        log_event("hw_lock_denied", tool=tool, requester=data.get("agent_type", "main"), holder=lock.get("agent_type"))
        decide("PreToolUse", "deny",
               f"Hardware ist belegt durch '{lock.get('agent_type', lock.get('owner'))}'. Kein paralleler Zugriff: "
               f"auf dessen Ergebnis warten (Lock läuft nach {int(ttl)} s Inaktivität ab).")
    AGENT.mkdir(exist_ok=True)
    LOCK.write_text(json.dumps({"owner": owner, "agent_type": data.get("agent_type", "main"), "ts": nowt}),
                    encoding="utf-8")
    sys.exit(0)


if __name__ == "__main__":
    fail_closed(main)
