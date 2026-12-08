#!/usr/bin/env python3
"""Workflow-Status und Metriken für den agentischen Embedded-Workflow.

Zustand: .agent/state.json · Ereignisse (append-only): .agent/events.jsonl
Exit-Codes: 0 ok · 2 Bedienfehler · 3 Budget erschöpft · 4 Abschlussbedingungen nicht erfüllt

Befehle (Auswahl):
  init --task T --mode new|existing [--size S|M|L] [--session ID]
  phase P0..P7                      Phasenwechsel (Rücksprünge werden erkannt)
  increment --name N                neues Implementierungsinkrement (setzt inner-Zähler zurück)
  iter inner|hil|review|req --result pass|fail [--note X] [--req ID]
  hypothesis --text X | --id H1 --status confirmed|rejected
  await --gate G1 --summary X        auf Nutzerfreigabe warten
  approve --gate G1 [--note X]
  escalate --category E-… --knowledge K… --summary X
  resume --decision X               Antwort des Nutzers erhalten
  human --type correction|info|physical|approval|abort --knowledge K… --note X
                                    vom Menschen ausgelöste Intervention (für die Auswertung)
  pause --reason X · abort --reason X · done [--force]
  summary [--json|--brief] [--quiet-if-none]
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

PHASES = {"P0": "Kontext", "P1": "Requirements", "P2": "Design", "P3": "Testdesign",
          "P4": "Implementierung", "P5": "Host-Verifikation", "P6": "HIL", "P7": "Review/Abschluss"}
CATEGORIES = ["E-REQ", "E-ARCH", "E-STUCK", "E-HW", "E-SAFE", "E-INFO", "E-TOOL", "E-BUDGET", "E-DEV", "E-LIC"]
KNOWLEDGE = ["K1", "K2", "K3", "K4", "K5", "K6", "K7", "K8", "K9"]


def project_root() -> pathlib.Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return pathlib.Path(env)
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        return pathlib.Path(out.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return pathlib.Path.cwd()


ROOT = project_root()
AGENT = ROOT / ".agent"
STATE = AGENT / "state.json"
EVENTS = AGENT / "events.jsonl"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def config() -> dict:
    p = ROOT / "config" / "agent-config.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def load() -> dict:
    if not STATE.exists():
        sys.exit("Kein aktiver Workflow (.agent/state.json fehlt). Zuerst: workflow_state.py init …")
    return json.loads(STATE.read_text(encoding="utf-8"))


def save(st: dict) -> None:
    AGENT.mkdir(exist_ok=True)
    st["stop_blocks"] = 0  # jede explizite Statusaktion setzt den Stop-Hook-Zähler zurück
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE)


def event(kind: str, **data) -> None:
    AGENT.mkdir(exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": now(), "source": "workflow", "kind": kind, **data}, ensure_ascii=False) + "\n")


def git(*args) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def norm_phase(p: str) -> str:
    p = p.upper()
    if p in PHASES:
        return p
    for k, v in PHASES.items():
        if v.lower().startswith(p.lower()):
            return k
    sys.exit(f"Unbekannte Phase '{p}'. Gültig: {', '.join(PHASES)}")


# ---------------------------------------------------------------- Befehle
def cmd_init(a):
    if STATE.exists():
        st = json.loads(STATE.read_text(encoding="utf-8"))
        if st.get("status") not in ("done", "aborted") and not a.force:
            sys.exit(f"Workflow {st['task_id']} ist noch '{st['status']}'. Abschließen/abbrechen oder --force.")
        archive = AGENT / "history"
        archive.mkdir(exist_ok=True)
        STATE.replace(archive / f"{st['task_id']}.json")
    budgets = {**{"inner_per_increment": 6, "hil_total": 8, "hil_per_requirement": 4, "review_rounds": 3,
                  "requirement_rounds": 3, "hypotheses_per_symptom": 3, "token_soft_limit": 0},
               **config().get("budgets", {})}
    slug = re.sub(r"[^a-z0-9]+", "-", a.task.lower()).strip("-")[:30]
    st = {"task_id": f"T-{dt.datetime.now(dt.timezone.utc):%Y%m%d-%H%M%S}-{slug}", "task": a.task, "mode": a.mode,
          "size": a.size, "session_id": a.session or "", "base_ref": git("rev-parse", "HEAD") or "HEAD",
          "started_at": now(), "finished_at": None, "status": "in_progress", "phase": "P0",
          "phase_history": [{"phase": "P0", "start": now()}], "backtracks": 0,
          "counters": {"inner": 0, "hil": 0, "review": 0, "req": 0}, "per_req_hil": {},
          "increment": {"no": 0, "name": "", "inner": 0}, "hypotheses": [], "escalations": [],
          "approvals": [], "human_interventions": [], "budgets": budgets, "stop_blocks": 0}
    save(st)
    event("init", task_id=st["task_id"], mode=a.mode, size=a.size, session_id=st["session_id"])
    print(f"Workflow {st['task_id']} gestartet (Modus {a.mode}, Größe {a.size}). Basis: {st['base_ref'][:10]}")


def cmd_phase(a):
    st = load()
    p = norm_phase(a.phase)
    if p == st["phase"]:
        print(f"Bereits in {p}")
        return
    back = int(p[1]) < int(st["phase"][1])
    st["phase_history"][-1]["end"] = now()
    st["phase_history"].append({"phase": p, "start": now(), "backtrack": back})
    st["backtracks"] += int(back)
    old, st["phase"] = st["phase"], p
    save(st)
    event("phase", task_id=st["task_id"], frm=old, to=p, backtrack=back)
    print(f"{old} → {p} ({PHASES[p]})" + ("  [Rücksprung]" if back else ""))


def cmd_increment(a):
    st = load()
    st["increment"] = {"no": st["increment"]["no"] + 1, "name": a.name, "inner": 0}
    save(st)
    event("increment", task_id=st["task_id"], no=st["increment"]["no"], name=a.name)
    print(f"Inkrement {st['increment']['no']}: {a.name}")


def cmd_iter(a):
    st = load()
    loop, b = a.loop, st["budgets"]
    st["counters"][loop] = st["counters"].get(loop, 0) + 1
    exhausted = []
    if loop == "inner":
        st["increment"]["inner"] += 1
        if st["increment"]["inner"] >= b["inner_per_increment"] and a.result == "fail":
            exhausted.append(f"inner_per_increment={b['inner_per_increment']}")
    elif loop == "hil":
        if a.req:
            st["per_req_hil"][a.req] = st["per_req_hil"].get(a.req, 0) + 1
            if st["per_req_hil"][a.req] >= b["hil_per_requirement"] and a.result == "fail":
                exhausted.append(f"hil_per_requirement={b['hil_per_requirement']} ({a.req})")
        if st["counters"]["hil"] >= b["hil_total"] and a.result == "fail":
            exhausted.append(f"hil_total={b['hil_total']}")
    elif loop == "review" and st["counters"]["review"] >= b["review_rounds"] and a.result == "fail":
        exhausted.append(f"review_rounds={b['review_rounds']}")
    elif loop == "req" and st["counters"]["req"] >= b["requirement_rounds"] and a.result == "fail":
        exhausted.append(f"requirement_rounds={b['requirement_rounds']}")
    save(st)
    event("iter", task_id=st["task_id"], loop=loop, result=a.result, note=a.note, req=a.req,
          phase=st["phase"], increment=st["increment"]["no"])
    print(f"{loop} #{st['counters'][loop]}: {a.result}")
    if exhausted:
        print("BUDGET_EXHAUSTED: " + ", ".join(exhausted) +
              " → Ansatz grundlegend wechseln ist ausgeschöpft: eskalieren (E-STUCK bzw. E-BUDGET).")
        sys.exit(3)


def cmd_hypothesis(a):
    st = load()
    if a.id:
        for h in st["hypotheses"]:
            if h["id"] == a.id:
                h["status"], h["closed_at"] = a.status, now()
                break
        else:
            sys.exit(f"Hypothese {a.id} nicht gefunden")
        msg = f"{a.id} → {a.status}"
    else:
        hid = f"H{len(st['hypotheses']) + 1}"
        st["hypotheses"].append({"id": hid, "text": a.text, "status": "open", "phase": st["phase"], "opened_at": now()})
        msg = f"{hid} eröffnet"
    rejected = sum(1 for h in st["hypotheses"] if h["status"] == "rejected" and h.get("closed_at", "") >= st.get("last_resume", ""))
    save(st)
    event("hypothesis", task_id=st["task_id"], id=a.id or msg.split()[0], text=a.text, status=a.status or "open")
    print(msg)
    if a.status == "rejected" and rejected >= st["budgets"]["hypotheses_per_symptom"]:
        print(f"HINWEIS: {rejected} verworfene Hypothesen seit letzter Nutzerentscheidung – E-STUCK prüfen.")


def cmd_await(a):
    st = load()
    st["status"] = "awaiting_user"
    st["approvals"].append({"gate": a.gate, "requested_at": now(), "summary": a.summary, "approved_at": None})
    save(st)
    event("await", task_id=st["task_id"], gate=a.gate, summary=a.summary, phase=st["phase"])
    print(f"Warte auf Freigabe {a.gate}.")


def cmd_approve(a):
    st = load()
    for ap in reversed(st["approvals"]):
        if ap["gate"] == a.gate and not ap["approved_at"]:
            ap["approved_at"], ap["note"] = now(), a.note
            wait = (parse_ts(ap["approved_at"]) - parse_ts(ap["requested_at"])).total_seconds()
            break
    else:
        st["approvals"].append({"gate": a.gate, "requested_at": now(), "approved_at": now(), "note": a.note})
        wait = 0
    st["status"], st["last_resume"] = "in_progress", now()
    save(st)
    event("approve", task_id=st["task_id"], gate=a.gate, note=a.note, wait_s=wait)
    print(f"{a.gate} freigegeben.")


def cmd_escalate(a):
    st = load()
    eid = f"ESC-{len(st['escalations']) + 1}"
    st["escalations"].append({"id": eid, "category": a.category, "knowledge": a.knowledge, "summary": a.summary,
                              "phase": st["phase"], "raised_at": now(), "resolved_at": None, "decision": None})
    st["status"] = "awaiting_user"
    save(st)
    event("escalate", task_id=st["task_id"], id=eid, category=a.category, knowledge=a.knowledge,
          summary=a.summary, phase=st["phase"])
    print(f"{eid} [{a.category}/{a.knowledge}] protokolliert. Jetzt die Eskalationsnachricht an den Nutzer schreiben.")


def cmd_resume(a):
    st = load()
    open_esc = [e for e in st["escalations"] if not e["resolved_at"]]
    wait = None
    if open_esc:
        e = open_esc[-1]
        e["resolved_at"], e["decision"] = now(), a.decision
        wait = (parse_ts(e["resolved_at"]) - parse_ts(e["raised_at"])).total_seconds()
    st["status"], st["last_resume"] = "in_progress", now()
    save(st)
    event("resume", task_id=st["task_id"], decision=a.decision, escalation=open_esc[-1]["id"] if open_esc else None,
          wait_s=wait)
    print("Fortgesetzt.")


def cmd_human(a):
    st = load()
    st["human_interventions"].append({"type": a.type, "knowledge": a.knowledge, "note": a.note,
                                      "phase": st["phase"], "at": now()})
    save(st)
    event("human", task_id=st["task_id"], type=a.type, knowledge=a.knowledge, note=a.note, phase=st["phase"])
    print("Menschliche Intervention protokolliert.")


def cmd_pause(a):
    st = load()
    st["status"] = "paused"
    save(st)
    event("pause", task_id=st["task_id"], reason=a.reason, phase=st["phase"])
    print("Pausiert. Fortsetzen mit: workflow_state.py resume --decision \"…\"")


def cmd_abort(a):
    st = load()
    st["status"], st["finished_at"] = "aborted", now()
    st["phase_history"][-1]["end"] = now()
    save(st)
    event("abort", task_id=st["task_id"], reason=a.reason, phase=st["phase"])
    print("Workflow abgebrochen.")


def done_problems(st: dict) -> list:
    probs = []
    gates_file = AGENT / "gates" / "latest.json"
    if not gates_file.exists():
        return ["keine Gate-Ergebnisse (.agent/gates/latest.json) – /verify ausführen"]
    gates = json.loads(gates_file.read_text(encoding="utf-8"))
    if gates.get("overall") != "PASS":
        probs.append(f"Quality-Gates: {gates.get('overall')} (fehlgeschlagen: "
                     f"{[g['name'] for g in gates['gates'] if g['status'] != 'PASS']})")
    gate_time = parse_ts(gates["timestamp"]).timestamp()
    proj = config().get("project", {})
    newer = []
    for d in proj.get("source_dirs", []) + proj.get("test_dirs", []):
        base = ROOT / d
        if base.is_dir():
            newer += [f.relative_to(ROOT).as_posix() for f in base.rglob("*")
                      if f.suffix in (".c", ".h") and f.stat().st_mtime > gate_time + 1]
    if newer:
        probs.append(f"Dateien nach dem letzten Gate-Lauf geändert: {newer[:5]} – Gates erneut ausführen")
    tr = subprocess.run([sys.executable, str(ROOT / "tools/trace/trace_check.py"), "--require-hil"],
                        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if tr.returncode != 0:
        probs.append("Traceability (inkl. HIL-Nachweis) unvollständig: " +
                     "; ".join(l for l in tr.stdout.splitlines() if l.startswith("ERROR"))[:600])
    if [e for e in st["escalations"] if not e["resolved_at"]]:
        probs.append("offene Eskalationen")
    return probs


def cmd_done(a):
    st = load()
    probs = done_problems(st)
    if probs and not a.force:
        print("Abschluss nicht möglich:\n- " + "\n- ".join(probs))
        sys.exit(4)
    st["status"], st["finished_at"] = "done", now()
    st["phase_history"][-1]["end"] = now()
    st["forced_done"] = bool(probs)
    save(st)
    event("done", task_id=st["task_id"], forced=bool(probs), open_problems=probs)
    print("Workflow abgeschlossen." + (" (erzwungen, offene Punkte im Report nennen)" if probs else ""))


def task_events(st: dict) -> list:
    if not EVENTS.exists():
        return []
    start, end = st["started_at"], st.get("finished_at") or "9999"
    out = []
    for line in EVENTS.read_text(encoding="utf-8").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if start <= ev.get("ts", "") <= end:
            out.append(ev)
    return out


def build_summary(st: dict) -> dict:
    evs = task_events(st)
    hook_kinds = {}
    subagents = {}
    for ev in evs:
        if ev.get("source") == "hook":
            hook_kinds[ev["kind"]] = hook_kinds.get(ev["kind"], 0) + 1
            if ev["kind"] == "subagent_start":
                subagents[ev.get("agent_type", "?")] = subagents.get(ev.get("agent_type", "?"), 0) + 1
    gates_runs = [e for e in evs if e.get("source") == "gates"]
    end = parse_ts(st["finished_at"]) if st.get("finished_at") else dt.datetime.now(dt.timezone.utc)
    total = (end - parse_ts(st["started_at"])).total_seconds()
    wait = sum(e.get("wait_s") or 0 for e in evs if e.get("kind") in ("resume", "approve"))
    phases = {}
    for ph in st["phase_history"]:
        e = parse_ts(ph["end"]) if ph.get("end") else end
        phases[ph["phase"]] = phases.get(ph["phase"], 0) + (e - parse_ts(ph["start"])).total_seconds()
    by = lambda items, key: {k: sum(1 for i in items if i.get(key) == k) for k in sorted({i.get(key) for i in items})}
    return {
        "task_id": st["task_id"], "task": st["task"], "mode": st["mode"], "size": st.get("size"),
        "status": st["status"], "phase": st["phase"],
        "duration_s": round(total), "human_wait_s": round(wait), "agent_time_s": round(total - wait),
        "phase_duration_s": {k: round(v) for k, v in phases.items()}, "backtracks": st["backtracks"],
        "iterations": st["counters"], "hil_per_requirement": st["per_req_hil"], "increments": st["increment"]["no"],
        "tool_events": hook_kinds, "subagent_runs": subagents,
        "gate_runs": len(gates_runs), "gate_last": gates_runs[-1]["overall"] if gates_runs else None,
        "hypotheses": {"total": len(st["hypotheses"]), **by(st["hypotheses"], "status")},
        "escalations": {"total": len(st["escalations"]), "by_category": by(st["escalations"], "category"),
                        "by_knowledge": by(st["escalations"], "knowledge")},
        "human_interventions": {"total": len(st["human_interventions"]),
                                "by_type": by(st["human_interventions"], "type"),
                                "by_knowledge": by(st["human_interventions"], "knowledge")},
        "approvals": len([x for x in st["approvals"] if x.get("approved_at")]),
        "forced_done": st.get("forced_done", False),
    }


def cmd_summary(a):
    if not STATE.exists():
        if a.quiet_if_none:
            return
        sys.exit("Kein Workflow-Zustand vorhanden.")
    st = load()
    s = build_summary(st)
    if a.json:
        print(json.dumps(s, indent=2, ensure_ascii=False))
        return
    if a.brief:
        if st["status"] in ("done", "aborted"):
            return
        print(f"[embedded-workflow] Aktive Aufgabe {s['task_id']}: \"{s['task']}\" – Status {s['status']}, "
              f"Phase {s['phase']} ({PHASES[s['phase']]}). Iterationen {s['iterations']}. "
              f"Offene Eskalationen: {sum(1 for e in st['escalations'] if not e['resolved_at'])}. "
              f"Weiter nach Skill embedded-workflow; Details: python3 tools/metrics/workflow_state.py summary")
        return
    print(f"Aufgabe       {s['task_id']} – {s['task']}")
    print(f"Status        {s['status']}, Phase {s['phase']} ({PHASES[s['phase']]}), Modus {s['mode']}, Größe {s['size']}")
    print(f"Dauer         gesamt {s['duration_s']} s · Agent {s['agent_time_s']} s · Warten auf Mensch {s['human_wait_s']} s")
    print(f"Phasen [s]    {s['phase_duration_s']}  Rücksprünge: {s['backtracks']}")
    print(f"Iterationen   {s['iterations']}  Inkremente: {s['increments']}  HIL/Req: {s['hil_per_requirement']}")
    print(f"Tool-Events   {s['tool_events']}  Subagenten: {s['subagent_runs']}")
    print(f"Gates         {s['gate_runs']} Läufe, zuletzt {s['gate_last']}")
    print(f"Hypothesen    {s['hypotheses']}")
    print(f"Eskalationen  {s['escalations']}")
    print(f"Interventionen {s['human_interventions']}  Freigaben: {s['approvals']}")


def main():
    ap = argparse.ArgumentParser(description="Workflow-Status für den Embedded-Agenten",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("--task", required=True)
    p.add_argument("--mode", choices=["new", "existing"], required=True)
    p.add_argument("--size", choices=["S", "M", "L"], default="M"); p.add_argument("--session", default="")
    p.add_argument("--force", action="store_true"); p.set_defaults(f=cmd_init)
    p = sub.add_parser("phase"); p.add_argument("phase"); p.set_defaults(f=cmd_phase)
    p = sub.add_parser("increment"); p.add_argument("--name", required=True); p.set_defaults(f=cmd_increment)
    p = sub.add_parser("iter"); p.add_argument("loop", choices=["inner", "hil", "review", "req"])
    p.add_argument("--result", choices=["pass", "fail"], required=True); p.add_argument("--note", default="")
    p.add_argument("--req", default=None); p.set_defaults(f=cmd_iter)
    p = sub.add_parser("hypothesis"); p.add_argument("--text", default=None); p.add_argument("--id", default=None)
    p.add_argument("--status", choices=["confirmed", "rejected"], default=None); p.set_defaults(f=cmd_hypothesis)
    p = sub.add_parser("await"); p.add_argument("--gate", required=True); p.add_argument("--summary", default="")
    p.set_defaults(f=cmd_await)
    p = sub.add_parser("approve"); p.add_argument("--gate", required=True); p.add_argument("--note", default="")
    p.set_defaults(f=cmd_approve)
    p = sub.add_parser("escalate"); p.add_argument("--category", choices=CATEGORIES, required=True)
    p.add_argument("--knowledge", choices=KNOWLEDGE, required=True); p.add_argument("--summary", required=True)
    p.set_defaults(f=cmd_escalate)
    p = sub.add_parser("resume"); p.add_argument("--decision", required=True); p.set_defaults(f=cmd_resume)
    p = sub.add_parser("human"); p.add_argument("--type", required=True,
                                                choices=["correction", "info", "physical", "approval", "abort"])
    p.add_argument("--knowledge", choices=KNOWLEDGE, required=True); p.add_argument("--note", default="")
    p.set_defaults(f=cmd_human)
    p = sub.add_parser("pause"); p.add_argument("--reason", required=True); p.set_defaults(f=cmd_pause)
    p = sub.add_parser("abort"); p.add_argument("--reason", required=True); p.set_defaults(f=cmd_abort)
    p = sub.add_parser("done"); p.add_argument("--force", action="store_true"); p.set_defaults(f=cmd_done)
    p = sub.add_parser("summary"); p.add_argument("--json", action="store_true"); p.add_argument("--brief", action="store_true")
    p.add_argument("--quiet-if-none", action="store_true"); p.set_defaults(f=cmd_summary)
    a = ap.parse_args()
    if a.cmd == "hypothesis" and not a.id and not a.text:
        ap.error("hypothesis braucht --text (neu) oder --id/--status (schließen)")
    if a.cmd == "hypothesis" and a.id and not a.status:
        ap.error("--id braucht --status")
    a.f(a)


if __name__ == "__main__":
    main()
