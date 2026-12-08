#!/usr/bin/env python3
"""Token-Verbrauch einer Claude-Code-Sitzung (Hauptagent + Subagenten), optional je Workflow-Phase.

Quelle: Sitzungstranskripte unter ~/.claude/projects/<projekt>/<session>.jsonl und
        ~/.claude/projects/<projekt>/<session>/subagents/agent-*.jsonl
Phasenzuordnung über die Zeitstempel der Phasenwechsel in .agent/events.jsonl.

Aufruf: token_report.py [--session ID] [--by-phase] [--json] [--claude-dir ~/.claude]
Ohne --session: session_id aus .agent/state.json, sonst jüngste Sitzung dieses Projekts.

Hinweise: Das Transkriptformat ist ein internes Format von Claude Code und kann sich ändern – Zahlen
stichprobenartig mit /usage bzw. headless `--output-format json` (total_cost_usd, modelUsage) abgleichen.
Gestreamte Antworten erscheinen ggf. mehrfach; dedupliziert wird über (message.id, requestId).
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

FIELDS = ["input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"]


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


def parse_ts(s):
    try:
        return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def find_session(projects: pathlib.Path, session: str):
    if session:
        for d in projects.iterdir() if projects.is_dir() else []:
            f = d / f"{session}.jsonl"
            if f.exists():
                return f
        return None
    best = None
    for f in projects.glob("*/*.jsonl"):
        try:
            with f.open(encoding="utf-8") as fh:
                for _, line in zip(range(40), fh):
                    if f'"cwd":"{ROOT}"' in line.replace(" ", "") or f'"cwd": "{ROOT}"' in line:
                        if best is None or f.stat().st_mtime > best.stat().st_mtime:
                            best = f
                        break
        except OSError:
            continue
    return best


def read_usage(path: pathlib.Path, source: str) -> list:
    records = {}
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            msg = obj.get("message") if isinstance(obj.get("message"), dict) else None
            if obj.get("type") != "assistant" or not msg or not isinstance(msg.get("usage"), dict):
                continue
            key = (msg.get("id"), obj.get("requestId")) if msg.get("id") else (obj.get("uuid"), None)
            u = msg["usage"]
            records[key] = {"ts": obj.get("timestamp"), "model": msg.get("model", "?"), "source": source,
                            **{f: int(u.get(f) or 0) for f in FIELDS}}
    return list(records.values())


def subagent_label(f: pathlib.Path) -> str:
    meta = f.with_suffix(".meta.json")
    if meta.exists():
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
            for k in ("agentType", "agent_type", "subagent_type", "name"):
                if m.get(k):
                    return f"subagent:{m[k]}"
        except (json.JSONDecodeError, OSError):
            pass
    return f"subagent:{f.stem}"


def phase_intervals() -> list:
    ev = ROOT / ".agent" / "events.jsonl"
    out = []
    if not ev.exists():
        return out
    for line in ev.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("source") == "workflow" and e.get("kind") == "init":
            out.append((parse_ts(e["ts"]), "P0"))
        elif e.get("source") == "workflow" and e.get("kind") == "phase":
            out.append((parse_ts(e["ts"]), e["to"]))
    return sorted(out)


def phase_at(ts, intervals) -> str:
    current = "vor Workflow"
    for start, ph in intervals:
        if ts and start and ts >= start:
            current = ph
    return current


def add(acc: dict, key: str, r: dict):
    a = acc.setdefault(key, {f: 0 for f in FIELDS} | {"requests": 0})
    for f in FIELDS:
        a[f] += r[f]
    a["requests"] += 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--session", default="")
    ap.add_argument("--by-phase", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--claude-dir", default=str(pathlib.Path.home() / ".claude"))
    a = ap.parse_args()

    session = a.session
    state = ROOT / ".agent" / "state.json"
    if not session and state.exists():
        session = json.loads(state.read_text(encoding="utf-8")).get("session_id", "")
    projects = pathlib.Path(a.claude_dir).expanduser() / "projects"
    main_file = find_session(projects, session)
    if not main_file:
        print("Keine Sitzungsdatei gefunden (Sitzungs-ID angeben mit --session).", file=sys.stderr)
        return 1

    records = read_usage(main_file, "main")
    sub_dir = main_file.with_suffix("") / "subagents"
    if sub_dir.is_dir():
        for f in sorted(sub_dir.glob("agent-*.jsonl")):
            records += read_usage(f, subagent_label(f))

    intervals = phase_intervals()
    total, by_source, by_phase, by_model = {}, {}, {}, {}
    for r in records:
        add(total, "total", r)
        add(by_source, r["source"], r)
        add(by_model, r["model"], r)
        if a.by_phase:
            add(by_phase, phase_at(parse_ts(r["ts"]), intervals), r)

    result = {"session_file": str(main_file), "total": total.get("total", {}), "by_source": by_source,
              "by_model": by_model}
    if a.by_phase:
        result["by_phase"] = dict(sorted(by_phase.items()))
    if a.json:
        print(json.dumps(result, indent=2))
        return 0

    def table(title, data):
        print(f"\n{title}")
        print(f"{'':28} {'input':>10} {'output':>10} {'cache_w':>11} {'cache_r':>12} {'req':>6}")
        for k, v in data.items():
            print(f"{k[:28]:28} {v['input_tokens']:>10} {v['output_tokens']:>10} "
                  f"{v['cache_creation_input_tokens']:>11} {v['cache_read_input_tokens']:>12} {v['requests']:>6}")

    print(f"Sitzung: {main_file}")
    table("Gesamt", total)
    table("Nach Quelle", by_source)
    if a.by_phase:
        table("Nach Phase", result["by_phase"])
    table("Nach Modell", by_model)
    return 0


if __name__ == "__main__":
    sys.exit(main())
