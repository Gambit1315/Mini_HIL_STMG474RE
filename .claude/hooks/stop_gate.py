#!/usr/bin/env python3
"""Stop-Hook: verhindert, dass Claude einen aktiven Embedded-Workflow still beendet.

Erlaubt das Beenden, wenn: kein Workflow aktiv ist, Status awaiting_user/paused/done/aborted ist,
der Hook in diesem Turn schon blockiert hat (stop_hook_active) oder die maximale Blockzahl erreicht ist.
Abschalten: Umgebungsvariable EMB_STOP_GATE=0 oder config stop_gate.enabled=false.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import AGENT, config, log_event, read_input  # noqa: E402

STATE = AGENT / "state.json"


def main() -> None:
    d = read_input()
    sg = config().get("stop_gate", {})
    if os.environ.get("EMB_STOP_GATE") == "0" or not sg.get("enabled", True):
        sys.exit(0)
    if not STATE.exists():
        sys.exit(0)
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        sys.exit(0)
    if st.get("status") != "in_progress":
        sys.exit(0)
    blocks = int(st.get("stop_blocks", 0))
    if d.get("stop_hook_active") or blocks >= int(sg.get("max_consecutive_blocks", 3)):
        log_event("stop_forced", task_id=st.get("task_id"), phase=st.get("phase"), blocks=blocks)
        sys.exit(0)
    st["stop_blocks"] = blocks + 1
    STATE.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
    log_event("stop_blocked", task_id=st.get("task_id"), phase=st.get("phase"))
    reason = (f"Embedded-Workflow {st.get('task_id')} ist in Phase {st.get('phase')} noch aktiv. "
              "Arbeite weiter – oder setze den Status explizit: "
              "Blockade/Entscheidung nötig → `python3 tools/metrics/workflow_state.py escalate --category E-… "
              "--knowledge K… --summary \"…\"` und Eskalationsnachricht schreiben; "
              "Freigabe nötig → `… await --gate G1 --summary \"…\"`; "
              "Nutzer hat nur eine Zwischenfrage gestellt → `… pause --reason \"…\"`; "
              "alles belegt → `… done`.")
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
