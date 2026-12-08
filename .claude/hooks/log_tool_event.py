#!/usr/bin/env python3
"""Protokolliert relevante Ereignisse automatisch nach .agent/events.jsonl (unabhängig von der Selbstauskunft
des Agenten): Builds, Tests, Gate-Läufe, Flash-/Capture-/Debug-Aufrufe, Subagent-Start/-Ende."""
import re
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from _common import hw_servers, log_event, read_input, server_of  # noqa: E402

BASH_KINDS = [
    ("gates", r"quality_gates\.sh"),
    ("static_analysis", r"\b(clang-tidy|cppcheck|lizard)\b"),
    ("test", r"\b(ctest|unity|gtest|pytest)\b|run_host_tests"),
    ("build", r"\b(cmake --build|ninja|make|idf\.py build|west build|arm-none-eabi-gcc)\b"),
    ("workflow", r"tools/metrics/workflow_state\.py"),
]


def main() -> None:
    d = read_input()
    ev = d.get("hook_event_name", "")
    agent = d.get("agent_type") or "main"
    if ev in ("SubagentStart", "SubagentStop"):
        log_event("subagent_start" if ev == "SubagentStart" else "subagent_stop", agent_type=agent,
                  agent_id=d.get("agent_id"))
        return
    ok = ev != "PostToolUseFailure"
    tool = d.get("tool_name", "")
    if tool in ("Bash", "PowerShell"):
        cmd = (d.get("tool_input") or {}).get("command", "")
        if re.search(r"tools/metrics/workflow_state\.py", cmd):
            return  # Workflow-Befehle protokollieren sich selbst
        for kind, rx in BASH_KINDS:
            if kind != "workflow" and re.search(rx, cmd):
                log_event(kind, agent_type=agent, ok=ok, cmd=cmd[:200])
        return
    hw = hw_servers()
    server, name = server_of(tool)
    if server in hw["debuggers"]:
        kind = "flash" if re.search(hw["flash_rx"], name, re.I) else "debug"
    elif server in hw["analyzers"]:
        kind = "capture" if re.search(hw["capture_rx"], name, re.I) else "la_other"
    else:
        return
    log_event(kind, agent_type=agent, tool=name, ok=ok)


if __name__ == "__main__":
    main()
