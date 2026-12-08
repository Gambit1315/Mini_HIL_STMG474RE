#!/usr/bin/env bash
# Reproduzierbarer Headless-Lauf für Thesis-Experimente (eine Aufgabe = ein Lauf).
#
# Neuer Lauf:     tools/experiment/run_experiment.sh run <task.md> <label> [Optionen]
# Fortsetzen:     tools/experiment/run_experiment.sh resume <laufverzeichnis> "<Antwort des Menschen>"
#                 (nach einer Eskalation oder Freigabe G1; die Wartezeit wird von workflow_state.py gemessen)
# Optionen:
#   --no-skills        Skill-Tool sperren (Ablation: nur CLAUDE.md)
#   --no-hooks         alle Hooks deaktivieren (Ablation: keine Erzwingung, keine automatische Zählung)
#   --budget-usd N     harte Kostengrenze pro Aufruf (Standard 20)
#   --model M          Modell festlegen (für Vergleichbarkeit immer angeben)
#   --permission-mode  Standard acceptEdits; MCP-Tools müssen in den permissions erlaubt sein
# Ergebnisse: experiments/<zeit>_<label>/ (stream.jsonl, result.json, workflow_summary.json, tokens.json, agent_state/)
set -euo pipefail
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8   # Windows: Python sonst im ANSI-Zeichensatz
ROOT="$(git rev-parse --show-toplevel)"; cd "$ROOT"

collect() {  # $1 Laufverzeichnis
  local out="$1"
  python3 - "$out" <<'PY'
import json, sys, pathlib
out = pathlib.Path(sys.argv[1])
res = None
for line in (out / "stream.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
    try:
        o = json.loads(line)
    except json.JSONDecodeError:
        continue
    if o.get("type") == "result":
        res = o
if res:
    (out / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    (out / "session_id").write_text(res.get("session_id", ""), encoding="utf-8")
    print(f"Ergebnis: {res.get('subtype')} · Turns {res.get('num_turns')} · Kosten {res.get('total_cost_usd')} USD")
else:
    print("Kein result-Objekt im Stream gefunden.")
PY
  python3 tools/metrics/workflow_state.py summary --json > "$out/workflow_summary.json" 2>/dev/null || true
  local sid; sid="$(cat "$out/session_id" 2>/dev/null || true)"
  python3 tools/metrics/token_report.py ${sid:+--session "$sid"} --by-phase --json > "$out/tokens.json" 2>/dev/null || true
  rm -rf "$out/agent_state"; cp -r .agent "$out/agent_state" 2>/dev/null || true
  git diff --stat "$(cat "$out/git_head.txt")" > "$out/diffstat.txt" 2>/dev/null || true
}

mode="${1:?run|resume}"; shift
case "$mode" in
  run)
    task="${1:?task.md}"; label="${2:?label}"; shift 2
    args=(); budget=20; perm="acceptEdits"
    while [ $# -gt 0 ]; do
      case "$1" in
        --no-skills) args+=(--disallowedTools Skill) ;;
        --no-hooks) args+=(--settings '{"disableAllHooks": true}') ;;
        --budget-usd) budget="$2"; shift ;;
        --model) args+=(--model "$2"); shift ;;
        --permission-mode) perm="$2"; shift ;;
        *) echo "Unbekannte Option $1" >&2; exit 2 ;;
      esac; shift
    done
    out="experiments/$(date -u +%Y%m%dT%H%M%SZ)_${label}"; mkdir -p "$out"
    git rev-parse HEAD > "$out/git_head.txt"; cp "$task" "$out/task.md"
    printf '%s\n' "${args[@]:-}" > "$out/args.txt"
    claude -p "$(cat "$task")" --output-format stream-json --verbose --max-budget-usd "$budget" \
      --permission-mode "$perm" "${args[@]}" > "$out/stream.jsonl" || true
    collect "$out"; echo "Laufverzeichnis: $out"
    ;;
  resume)
    out="${1:?Laufverzeichnis}"; answer="${2:?Antwort}"
    sid="$(cat "$out/session_id")"
    n=$(ls "$out"/stream*.jsonl | wc -l)
    mv "$out/stream.jsonl" "$out/stream_part$n.jsonl"
    claude -p --resume "$sid" "$answer" --output-format stream-json --verbose > "$out/stream.jsonl" || true
    echo "$(date -u +%FT%TZ) $answer" >> "$out/human_answers.txt"
    collect "$out"
    ;;
  *) echo "run|resume" >&2; exit 2 ;;
esac
