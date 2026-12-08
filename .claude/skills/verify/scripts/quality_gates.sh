#!/usr/bin/env bash
# Quality-Gates für Embedded-Firmware.
# Ergebnis: .agent/gates/latest.json, Logs: .agent/gates/logs/, Konsolen-Zusammenfassung.
#
# Aufruf:  quality_gates.sh [--changed] [--baseline]
#   --changed   nur geänderte Dateien seit base_ref (state.json) bzw. $GATES_BASE_REF prüfen;
#               Coverage über diff-cover (nur geänderte Zeilen), falls installiert
#   --baseline  vorhandene Befunde (clang-tidy, cppcheck, Komplexität) als Baseline speichern (Bestandsprojekte)
# Exit: 0 = PASS, 1 = FAIL, 2 = INCOMPLETE (nicht erlaubte SKIPs)
set -uo pipefail
export PYTHONUTF8=1 PYTHONIOENCODING=utf-8   # Windows: Python sonst im ANSI-Zeichensatz

ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
cd "$ROOT" || exit 1
CFG="config/agent-config.json"
OUT=".agent/gates"; LOG="$OUT/logs"; RES="$OUT/.results.tsv"
mkdir -p "$LOG" .agent/baseline
: > "$RES"

MODE="all"; BASELINE=0
for a in "$@"; do
  case "$a" in
    --changed) MODE="changed" ;;
    --baseline) BASELINE=1; MODE="all" ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unbekannte Option: $a" >&2; exit 2 ;;
  esac
done

# ---------- Hilfsfunktionen ----------
cfg() {  # Wert aus agent-config.json per Punktpfad; Listen werden mit Leerzeichen verbunden
  python3 -c 'import json,sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    sys.exit(0)
for k in sys.argv[2].split("."):
    d = d.get(k) if isinstance(d, dict) else None
    if d is None:
        sys.exit(0)
print(" ".join(map(str, d)) if isinstance(d, list) else d)' "$CFG" "$1"
}
have() { command -v "$1" >/dev/null 2>&1; }
record() { printf '%s\t%s\t%s\n' "$1" "$2" "$(printf '%s' "${3:-}" | tr '\n\t' '  ' | cut -c1-1500)" >> "$RES"; }
rel() { sed "s|$ROOT/||g"; }

bl() {  # Baseline-Vergleich: $1 Gate, $2 Befunddatei (Zeilen "datei|regel|zeile|text"); Exit 1 bei neuen Befunden
  python3 - "$1" "$2" "$BASELINE" <<'PY'
import collections, json, os, sys
gate, path, make = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
rows = [l.rstrip("\n").split("|", 3) for l in open(path, encoding="utf-8", errors="replace") if l.count("|") >= 1]
cnt = collections.Counter((r[0], r[1]) for r in rows)
bfile = f".agent/baseline/{gate}.json"
if make:
    json.dump({f"{f}|{r}": n for (f, r), n in cnt.items()}, open(bfile, "w"), indent=1)
    print(f"Baseline gespeichert: {sum(cnt.values())} Befunde")
    sys.exit(0)
base = json.load(open(bfile)) if os.path.exists(bfile) else {}
new = []
for (f, r), n in cnt.items():
    extra = n - base.get(f"{f}|{r}", 0)
    if extra > 0:
        new += [x for x in rows if x[0] == f and x[1] == r][:extra]
for x in new[:25]:
    print(":".join(x[:1] + x[2:3]) + f" [{x[1]}] " + (x[3] if len(x) > 3 else ""))
if len(new) > 25:
    print(f"... und {len(new) - 25} weitere")
sys.exit(1 if new else 0)
PY
}

SRC_DIRS="$(cfg project.source_dirs)"; TEST_DIRS="$(cfg project.test_dirs)"; EXCL="$(cfg project.excluded_dirs)"
excluded() { for e in $EXCL; do case "$1" in "$e"/*|*/"$e"/*) return 0 ;; esac; done; return 1; }

BASE="${GATES_BASE_REF:-}"
if [ -z "$BASE" ] && [ -f .agent/state.json ]; then
  BASE="$(python3 -c 'import json; print(json.load(open(".agent/state.json")).get("base_ref") or "")' 2>/dev/null)"
fi
[ -z "$BASE" ] && BASE="HEAD"

collect_files() {
  if [ "$MODE" = "changed" ]; then
    { git diff --name-only "$BASE" -- 2>/dev/null; git ls-files --others --exclude-standard 2>/dev/null; } | sort -u
  else
    for d in $SRC_DIRS $TEST_DIRS; do [ -d "$d" ] && find "$d" -type f; done
  fi | grep -E '\.(c|h)$' | while read -r f; do
    [ -f "$f" ] || continue
    excluded "$f" && continue
    for d in $SRC_DIRS $TEST_DIRS; do case "$f" in "$d"/*) echo "$f"; break ;; esac; done
  done | sort -u
}
FILES="$(collect_files)"
SRC_FILES="$(for f in $FILES; do for d in $SRC_DIRS; do case "$f" in "$d"/*) echo "$f"; break ;; esac; done; done)"
SRC_C="$(printf '%s\n' $SRC_FILES | grep -E '\.c$' || true)"

echo "Quality-Gates · Modus: $MODE · Basis: $BASE · Dateien: $(printf '%s\n' $FILES | grep -c . || true)"

# ---------- G1 Format ----------
if ! have clang-format; then record format SKIP "clang-format nicht installiert"
elif [ -z "$FILES" ]; then record format PASS "keine Dateien"
else
  bad=""; for f in $FILES; do clang-format --dry-run -Werror --style=file "$f" >/dev/null 2>&1 || bad="$bad $f"; done
  if [ -z "$bad" ]; then record format PASS ""; else record format FAIL "nicht formatiert:$bad (Fix: clang-format -i <datei>)"; fi
fi

# ---------- G2 Target-Build ohne Warnungen ----------
BT="$(cfg commands.build_target)"
if [ -z "$BT" ]; then record build_target SKIP "commands.build_target fehlt"
else
  CT="$(cfg commands.configure_target)"; [ -n "$CT" ] && bash -c "$CT" > "$LOG/configure_target.log" 2>&1
  bash -c "$BT" > "$LOG/build_target.log" 2>&1; rc=$?
  warn="$(grep -E 'warning:' "$LOG/build_target.log" | rel | grep -vE '(^|/)third_party/' | sort -u | head -n 15)"
  if [ $rc -ne 0 ]; then record build_target FAIL "$(grep -E 'error|Error' "$LOG/build_target.log" | rel | head -n 15)"
  elif [ -n "$warn" ]; then record build_target FAIL "Warnungen: $warn"
  else record build_target PASS "$(tail -n 1 "$LOG/build_target.log")"; fi
fi

# ---------- G3 Host-Build + Unit-Tests ----------
BH="$(cfg commands.build_host)"; RT="$(cfg commands.run_host_tests)"; TESTS_OK=0
if [ -z "$BH" ] || [ -z "$RT" ]; then record unit_tests SKIP "commands.build_host/run_host_tests fehlt"
else
  CH="$(cfg commands.configure_host)"; [ -n "$CH" ] && bash -c "$CH" > "$LOG/configure_host.log" 2>&1
  if ! bash -c "$BH" > "$LOG/build_host.log" 2>&1; then
    record unit_tests FAIL "Host-Build: $(grep -E 'error' "$LOG/build_host.log" | rel | head -n 15)"
  elif ! bash -c "$RT" > "$LOG/unit_tests.log" 2>&1; then
    record unit_tests FAIL "$(grep -E 'FAIL|Failed|failed|Error|runtime error|AddressSanitizer' "$LOG/unit_tests.log" | rel | head -n 20)"
  else
    TESTS_OK=1; record unit_tests PASS "$(grep -E 'tests passed|Tests|OK' "$LOG/unit_tests.log" | tail -n 1)"
  fi
fi

# ---------- G4 Coverage ----------
LMIN="$(cfg gates.line_coverage_min)"; BMIN="$(cfg gates.branch_coverage_min)"; GC="$(cfg commands.coverage_gcovr_base)"
if [ -z "$GC" ] || ! have gcovr; then record coverage SKIP "gcovr oder commands.coverage_gcovr_base fehlt"
elif [ $TESTS_OK -ne 1 ]; then record coverage FAIL "Unit-Tests nicht bestanden – Coverage nicht bewertbar"
else
  bash -c "$GC --xml-pretty -o $OUT/coverage.xml --print-summary" > "$LOG/coverage.log" 2>&1
  if [ "$MODE" = "changed" ] && have diff-cover; then
    UNTR=""; diff-cover --help 2>/dev/null | grep -q -- '--include-untracked' && UNTR="--include-untracked"
    if diff-cover "$OUT/coverage.xml" --compare-branch="$BASE" $UNTR --fail-under="${LMIN:-90}" > "$LOG/diff_cover.log" 2>&1; then
      if grep -qi 'No lines' "$LOG/diff_cover.log"; then
        record coverage PASS "keine geänderten, coverage-relevanten Zeilen (Hinweis: neue .c-Dateien müssen im Host-Test-Build stehen)"
      else
        record coverage PASS "geänderte Zeilen: $(grep -E '^(Coverage|Total)' "$LOG/diff_cover.log" | tr '\n' ' ')"
      fi
    else
      record coverage FAIL "geänderte Zeilen unter ${LMIN}%: $(grep -E 'Coverage|Missing' "$LOG/diff_cover.log" | head -n 12)"
    fi
  else
    if bash -c "$GC --fail-under-line ${LMIN:-90} --fail-under-branch ${BMIN:-80} --print-summary" > "$LOG/coverage_check.log" 2>&1; then
      record coverage PASS "$(grep -E '^(lines|branches)' "$LOG/coverage_check.log" | tr '\n' ' ')"
    else
      record coverage FAIL "unter Schwelle (Zeilen ${LMIN}%, Zweige ${BMIN}%): $(grep -E '^(lines|branches)' "$LOG/coverage_check.log" | tr '\n' ' ')"
    fi
  fi
fi

# ---------- G5 clang-tidy ----------
DBS="$(cfg commands.compile_commands)"
if ! have clang-tidy; then record clang_tidy SKIP "clang-tidy nicht installiert"
elif [ -z "$SRC_C" ]; then record clang_tidy PASS "keine .c-Dateien"
else
  : > "$LOG/clang_tidy.txt"
  for f in $SRC_C; do
    db=""; for cand in $DBS; do
      if [ -f "$cand" ] && grep -q "$(basename "$f")" "$cand"; then db="$(dirname "$cand")"; break; fi
    done
    [ -z "$db" ] && { echo "$f|no-compile-db|0|nicht in compile_commands.json" >> "$LOG/clang_tidy.txt"; continue; }
    clang-tidy -p "$db" --quiet "$f" 2>/dev/null | rel | grep -E '^[^ ]+:[0-9]+:[0-9]+: (warning|error):' \
      | sed -E 's/^([^:]+):([0-9]+):[0-9]+: (warning|error): (.*) \[([^]]+)\]$/\1|\5|\2|\4/' >> "$LOG/clang_tidy.txt"
  done
  if out="$(bl clang_tidy "$LOG/clang_tidy.txt")"; then record clang_tidy PASS "$out"; else record clang_tidy FAIL "$out"; fi
fi

# ---------- G6 cppcheck + MISRA-Addon ----------
if ! have cppcheck; then record cppcheck_misra SKIP "cppcheck nicht installiert"
elif [ -z "$SRC_C" ]; then record cppcheck_misra PASS "keine .c-Dateien"
else
  INC=""; for d in $SRC_DIRS; do [ -d "$d" ] && for h in $(find "$d" -name '*.h' -exec dirname {} \; | sort -u); do INC="$INC -I$h"; done; done
  ADDON=""; [ -f config/misra.json ] && ADDON="--addon=config/misra.json"
  # shellcheck disable=SC2086
  cppcheck --std=c11 --enable=warning,style,performance,portability --inline-suppr \
    --suppress=missingIncludeSystem --suppress=missingInclude --suppress=unmatchedSuppression \
    --template='{file}|{id}|{line}|{message}' $INC $ADDON $SRC_C 2> "$LOG/cppcheck_raw.txt" > /dev/null
  grep -E '^[^|]+\|[^|]+\|[0-9]+\|' "$LOG/cppcheck_raw.txt" | rel > "$LOG/cppcheck.txt" || true
  if out="$(bl cppcheck "$LOG/cppcheck.txt")"; then record cppcheck_misra PASS "$out"; else record cppcheck_misra FAIL "$out"; fi
fi

# ---------- G7 Komplexität (HIS-angelehnt) ----------
if ! have lizard; then record complexity SKIP "lizard nicht installiert (pip install lizard)"
elif [ -z "$SRC_C" ]; then record complexity PASS "keine .c-Dateien"
else
  # shellcheck disable=SC2086
  lizard -C "$(cfg gates.ccn_max)" -L "$(cfg gates.function_length_max)" -a "$(cfg gates.params_max)" -w $SRC_C 2>/dev/null \
    | rel | sed -nE 's/^([^:]+):([0-9]+): warning: (.*)$/\1|complexity|\2|\3/p' > "$LOG/complexity.txt"
  if out="$(bl complexity "$LOG/complexity.txt")"; then record complexity PASS "$out"; else record complexity FAIL "$out"; fi
fi

# ---------- G8 Architekturregeln ----------
if [ ! -f tools/arch/arch_check.py ]; then record architecture SKIP "tools/arch/arch_check.py fehlt"
else
  # shellcheck disable=SC2086
  if out="$(python3 tools/arch/arch_check.py $([ "$MODE" = changed ] && echo "--files $SRC_FILES") 2>&1)"; then
    record architecture PASS "$(echo "$out" | tail -n 1)"
  else record architecture FAIL "$(echo "$out" | head -n 20)"; fi
fi

# ---------- G9 Speicherbudget ----------
FB="$(cfg gates.flash_budget_bytes)"; RB="$(cfg gates.ram_budget_bytes)"; SZ="$(cfg commands.size)"
if [ -z "$SZ" ] || [ "${FB:-0}" = "0" ] || [ "${RB:-0}" = "0" ]; then record memory_budget SKIP "Budget nicht konfiguriert"
elif ! out="$(bash -c "$SZ" 2>&1)"; then record memory_budget FAIL "size fehlgeschlagen: $out"
else
  read -r text data bss _ <<< "$(echo "$out" | awk 'NR==2{print $1, $2, $3}')"
  flash=$((text + data)); ram=$((data + bss))
  if [ "$flash" -le "$FB" ] && [ "$ram" -le "$RB" ]; then record memory_budget PASS "Flash $flash/$FB B, RAM $ram/$RB B"
  else record memory_budget FAIL "Flash $flash/$FB B, RAM $ram/$RB B"; fi
fi

# ---------- G9b Schreibsperre: geschützte Register/Bereiche (Quellcode + Firmware-Image) ----------
if [ ! -f tools/safety/protected_write_guard.py ] || [ ! -f config/protected-targets.json ]; then
  record protected_access FAIL "Sicherheitsmodul oder config/protected-targets.json fehlt (fail-closed)"
else
  pout="$(python3 tools/safety/protected_write_guard.py check-source 2>&1)"; prc=$?
  ELF="$(cfg commands.elf)"; irc=0; iout=""
  if [ -n "$ELF" ] && [ -f "$ELF" ]; then iout="$(python3 tools/safety/protected_write_guard.py check-image "$ELF" 2>&1)"; irc=$?; fi
  if [ $prc -eq 0 ] && [ $irc -eq 0 ]; then
    record protected_access PASS "Quellcode und Image ohne Zugriffe auf gesperrte Register/Bereiche${ELF:+ (Image: $ELF)}"
  else
    record protected_access FAIL "$(printf '%s\n%s' "$pout" "$iout" | grep -E '^(DENY|REVIEW|ASK)' | head -n 12) – bei REVIEW prüft ein Mensch und ergänzt ggf. review_allowlist"
  fi
fi

# ---------- G10 Traceability (ohne HIL-Nachweis; der folgt in P6/P7) ----------
if [ ! -f "$(cfg project.requirements_file)" ]; then record traceability SKIP "keine Requirements-Datei"
elif out="$(python3 tools/trace/trace_check.py 2>&1)"; then record traceability PASS "$(echo "$out" | tail -n 1)"
else record traceability FAIL "$(echo "$out" | grep -E 'ERROR' | head -n 15)"; fi

# ---------- Auswertung ----------
python3 - "$RES" "$MODE" "$BASE" "$BASELINE" "$(cfg gates.allow_skip)" <<'PY'
import collections, datetime, json, os, sys
res, mode, base, baseline, allow = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4] == "1", sys.argv[5].split()
gates = []
for line in open(res, encoding="utf-8"):
    name, status, detail = (line.rstrip("\n").split("\t") + ["", "", ""])[:3]
    gates.append({"name": name, "status": status, "detail": detail})
if any(g["status"] == "FAIL" for g in gates):
    overall = "FAIL"
elif any(g["status"] == "SKIP" and g["name"] not in allow for g in gates):
    overall = "INCOMPLETE"
else:
    overall = "PASS"
ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
doc = {"timestamp": ts, "mode": mode, "base_ref": base, "baseline_run": baseline, "overall": overall, "gates": gates}
json.dump(doc, open(".agent/gates/latest.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
# Regelhäufigkeit (Top-k-Pflege der CLAUDE.md-Liste)
if not baseline:
    freq_file = ".agent/gates/rule_frequency.json"
    freq = collections.Counter(json.load(open(freq_file)) if os.path.exists(freq_file) else {})
    for log in (".agent/gates/logs/cppcheck.txt", ".agent/gates/logs/clang_tidy.txt"):
        if os.path.exists(log):
            freq.update(l.split("|")[1] for l in open(log, encoding="utf-8", errors="replace") if l.count("|") >= 2)
    json.dump(dict(freq.most_common()), open(freq_file, "w"), indent=1)
with open(".agent/events.jsonl", "a", encoding="utf-8") as ev:
    ev.write(json.dumps({"ts": ts, "source": "gates", "kind": "gates", "mode": mode, "overall": overall,
                         "failed": [g["name"] for g in gates if g["status"] == "FAIL"]}) + "\n")
print(f"\n{'Gate':16} Status      Details")
for g in gates:
    print(f"{g['name']:16} {g['status']:10}  {g['detail'][:160]}")
print(f"\noverall: {overall}   (Details: .agent/gates/latest.json, Logs: .agent/gates/logs/)")
sys.exit({"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[overall])
PY
