#!/usr/bin/env bash
# Installiert das Kit in ein neues oder bestehendes Firmware-Projekt. Vorhandene Dateien werden NIE überschrieben.
# Aufruf: tools/install.sh <zielprojekt>
#         tools/install.sh --update <zielprojekt>
#   --update ersetzt nur Kit-Programmcode (Hooks, tools/, Skills außer board-knowledge, Agenten, .claude/settings.json).
#   Eigene Konfiguration (config/*.json, CLAUDE.md, board-knowledge, settings.local.json, docs/) bleibt unberührt.
#   Jede ersetzte, abweichende Datei wird vorher nach .kit-backup/<zeit>/ gesichert.
set -euo pipefail
UPDATE=0; [ "${1:-}" = "--update" ] && { UPDATE=1; shift; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"; DST="${1:?Zielprojekt angeben}"
mkdir -p "$DST"; cd "$DST"

if [ "$UPDATE" = 1 ]; then
  [ -d .claude/hooks ] || { echo "Kein installiertes Kit gefunden – ohne --update installieren." >&2; exit 2; }
  BK=".kit-backup/$(date -u +%Y%m%dT%H%M%SZ)"; n=0; c=0
  upd() {  # $1 Pfad relativ zum Kit (Datei oder Ordner)
    [ -e "$SRC/$1" ] || return 0
    while IFS= read -r -d '' f; do
      rel="${f#"$SRC"/}"
      if [ -f "$rel" ] && ! cmp -s "$f" "$rel"; then mkdir -p "$BK/$(dirname "$rel")"; cp "$rel" "$BK/$rel"; c=$((c + 1)); fi
      if [ ! -f "$rel" ] || ! cmp -s "$f" "$rel"; then mkdir -p "$(dirname "$rel")"; cp "$f" "$rel"; n=$((n + 1)); echo "  ~ $rel"; fi
    done < <(find "$SRC/$1" -type f -not -path '*/__pycache__/*' -print0)
  }
  echo "Aktualisiere Kit-Programmcode in $DST"
  upd .claude/hooks; upd .claude/agents; upd .claude/settings.json
  for s in "$SRC"/.claude/skills/*/; do b="$(basename "$s")"; [ "$b" = board-knowledge ] || upd ".claude/skills/$b"; done
  for t in metrics trace arch experiment safety target_debug; do upd "tools/$t"; done
  upd tools/install.sh
  chmod +x .claude/hooks/*.py .claude/skills/verify/scripts/*.sh tools/*/*.py tools/*/*.sh tools/install.sh 2>/dev/null || true
  if [ "$c" -gt 0 ]; then echo "$n Datei(en) aktualisiert, $c vorherige Fassung(en) gesichert in $BK."; else echo "$n Datei(en) aktualisiert."; fi
  grep -qxF ".kit-backup/" .gitignore 2>/dev/null || echo ".kit-backup/" >> .gitignore
  echo "Nicht verändert: config/*.json, CLAUDE.md, board-knowledge, settings.local.json, docs/."
  echo "Danach: Claude Code neu starten und  python3 tools/safety/test_guard.py  ausführen."
  exit 0
fi

put() {  # $1 Quelle relativ zum Kit, $2 Ziel relativ zum Projekt (optional)
  local s="$SRC/$1" d="${2:-$1}"
  if [ -e "$d" ]; then echo "  = vorhanden, nicht überschrieben: $d"; return 1; fi
  mkdir -p "$(dirname "$d")"; cp -r "$s" "$d"; echo "  + $d"
}

echo "Installiere nach $DST"
for s in "$SRC"/.claude/skills/*/; do put ".claude/skills/$(basename "$s")" || true; done
for a in "$SRC"/.claude/agents/*.md; do put ".claude/agents/$(basename "$a")" || true; done
put .claude/hooks || true
put tools/metrics || true; put tools/trace || true; put tools/arch || true; put tools/experiment || true; put tools/safety || true; put tools/target_debug || true
put config/agent-config.json || true; put config/misra.json || true
put config/target-debug.json || true
put config/protected-targets.json || echo "    → protected-targets.json existiert: NICHT überschrieben (Sicherheitskonfiguration)"
put .github/workflows/firmware-quality.yml || true
put .clang-tidy || echo "    → bestehendes .clang-tidy behalten; Kit-Profil liegt in $SRC/.clang-tidy"
put .clang-format || echo "    → bestehenden Stil behalten (Konsistenz vor Kit-Stil)"
put .claude/settings.json || echo "    → settings.json existiert: Hooks/Permissions aus $SRC/.claude/settings.json manuell zusammenführen"
put CLAUDE.md || { cp "$SRC/CLAUDE.md" CLAUDE.kit.md; echo "    → CLAUDE.md existiert: Kit-Fassung als CLAUDE.kit.md abgelegt, bitte zusammenführen"; }
mkdir -p docs/requirements docs/architecture/adr docs/verification .agent
[ -e docs/requirements/REQUIREMENTS.md ] || cp "$SRC/.claude/skills/requirements-ears/assets/REQUIREMENTS.template.md" docs/requirements/REQUIREMENTS.md
grep -qxF ".agent/hw.lock" .gitignore 2>/dev/null || printf '.agent/hw.lock\n.agent/gates/logs/\n' >> .gitignore
chmod +x .claude/hooks/*.py .claude/skills/verify/scripts/*.sh tools/*/*.py tools/*/*.sh 2>/dev/null || true

cat <<'TXT'

Nächste Schritte (Pflicht):
 1. config/agent-config.json: MCP-Servernamen, Build-/Testbefehle, Coverage-Filter, Speicherbudget.
 2. .claude/agents/hil-verifier.md: Tool-Muster mcp__<debugger>__* / mcp__<logic-analyzer>__* anpassen.
 3. .claude/skills/board-knowledge/SKILL.md von einer Fachperson ausfüllen lassen (Pins, LA-Kanäle, Clock, Errata).
 4. CLAUDE.md §8 ausfüllen. Bestandsprojekt: erste Sitzung mit "/legacy-onboarding" starten.
 5. config/protected-targets.json prüfen (project_target, mcp_servers, Adressen gegen RM0440/RM0449) und
    danach auf OS-Ebene sperren, z. B.: sudo chattr +i config/protected-targets.json tools/safety/* .claude/hooks/*
    Besser: Schutz-Hooks zusätzlich in die Managed Settings legen (siehe README, Abschnitt Schreibsperre).
 6. Werkzeuge prüfen: clang-format clang-tidy cppcheck gcovr lizard diff-cover python3 (>= 3.9).
TXT
