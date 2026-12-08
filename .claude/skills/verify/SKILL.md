---
name: verify
description: Führt die Quality-Gates der Firmware aus und interpretiert sie – Format, Target-Build ohne Warnungen, Host-Unit-Tests mit Sanitizern, Coverage geänderter Zeilen, clang-tidy, cppcheck mit MISRA-Addon, Komplexität (HIS), Architektur-/Include-Regeln, Speicherbudget, Schreibsperre für geschützte Register (Quellcode + ELF), Traceability. Verwende ihn vor jedem Commit, am Ende jedes Implementierungsinkrements und immer, wenn nach Prüfen, Lint, Coverage, statischer Analyse, MISRA oder „ist das fertig?" gefragt wird.
allowed-tools: Bash(bash ${CLAUDE_SKILL_DIR}/scripts/quality_gates.sh *) Bash(bash ${CLAUDE_SKILL_DIR}/scripts/quality_gates.sh) Bash(python3 tools/*)
---

# Quality-Gates

## Ausführen
- Während der Arbeit: `bash ${CLAUDE_SKILL_DIR}/scripts/quality_gates.sh --changed`
- Vor Abschluss einer Aufgabe zusätzlich einmal ohne `--changed`, wenn Header oder Build-Konfiguration geändert wurden.
- Bestandsprojekt, erster Lauf: `--baseline` (siehe Skill `legacy-onboarding`).
Ergebnis: Konsolentabelle, `.agent/gates/latest.json`, Logs in `.agent/gates/logs/`. Nur die relevanten Logzeilen lesen (`grep`, `tail`), nie ganze Logs in den Kontext laden.

## Reihenfolge beim Beheben
1. `build_target` / `unit_tests` – ohne grünen Build sind alle anderen Ergebnisse wertlos.
2. `coverage` – fehlende Tests ergänzen (Requirement-Bezug mit `@verifies`), nicht Code entfernen, um Prozente zu erhöhen.
3. `clang_tidy`, `cppcheck_misra`, `complexity`, `architecture` – Ursache im Code beheben.
   `protected_access` – Zugriff auf gesperrte Register/Bereiche entfernen. Nie umgehen; ist er fachlich nötig → E-SAFE.
4. `format` – `clang-format -i <datei>`.
5. `traceability` – fehlende `@req`/`@verifies`-Tags oder Requirement-IDs ergänzen.
Danach erneut ausführen, bis `overall: PASS`. Jede Runde: `python3 tools/metrics/workflow_state.py iter inner --result <pass|fail> --note "gates: <fehlgeschlagene Gates>"`.

## Verboten
- Befunde unterdrücken (`// NOLINT`, `cppcheck-suppress`, Ausnahmen in `.clang-tidy`), Schwellen in `config/agent-config.json` senken, Tests abschwächen oder löschen, Gates überspringen. Ist eine Unterdrückung fachlich richtig → Abweichung nach `embedded-c-standard` §11 und Eskalation E-DEV.

## Status-Bedeutung
| Status | Bedeutung | Reaktion |
|---|---|---|
| PASS | Gate erfüllt | – |
| FAIL | Befund | beheben |
| SKIP | Werkzeug/Konfiguration fehlt | im Report nennen; ist das Gate nicht in `gates.allow_skip`, ist `overall` INCOMPLETE → E-TOOL, falls nicht selbst behebbar |

## Typische Befunde und Ursachen
| Befund | häufige Ursache |
|---|---|
| `-Wconversion`/`-Wsign-conversion`, misra 10.x | Rechnung in `int` nach Integer-Promotion; Zwischenergebnis explizit in Zieltyp casten, Konstanten mit `U` |
| misra 15.6/15.7/16.4 | fehlende Klammern, fehlendes `else`/`default` |
| misra 17.7, cert-err33-c | Rückgabewert ignoriert – auswerten oder bewusst `(void)` mit Kommentar |
| complexity CCN > 10 | Funktion aufteilen, Lookup-Tabelle oder Zustandsfunktionen statt verschachtelter `if` |
| architecture: vendor include | Registerzugriff gehört nach `hal/port/`; oben nur `hal_*.h` verwenden |
| coverage geänderter Zeilen zu niedrig | Fehlerpfade (Timeouts, ungültige Parameter) nicht getestet – Fake liefert Fehlercode |
