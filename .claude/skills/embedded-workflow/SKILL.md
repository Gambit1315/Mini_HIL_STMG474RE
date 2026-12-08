---
name: embedded-workflow
description: V-Modell-Workflow für Embedded-Firmware-Aufgaben. Leitet aus einer Zielbeschreibung EARS-Requirements (mit Nutzerfreigabe), Design, Black-Box-Tests, inkrementelle Implementierung, Quality-Gates mit Coverage und HIL-Verifikation per Logic Analyzer/Debugger ab – mit Iterationsbudgets, Abbruch-/Eskalationsregeln und Metrik-Logging. Verwende diesen Skill IMMER, wenn eine Aufgabe Firmware-Verhalten, Peripherie, Treiber, Timing, Protokolle, Schnittstellen oder Hardware-Konfiguration eines Mikrocontrollers neu erstellt oder ändert – auch bei kurzen Aufträgen wie „lass die LED blinken", „implementiere den SPI-Treiber" oder „fix den UART-Bug" (feature, bugfix, refactoring, firmware, MCU, embedded).
argument-hint: "[Ziel in eigenen Worten]"
---

# Embedded V-Modell-Workflow

## Kernregeln (gelten während der gesamten Aufgabe)
- Phasen der Reihe nach abarbeiten. Deckt eine spätere Phase einen Fehler einer früheren auf, zurückspringen (V-Modell-Rückkopplung) und den Rücksprung mit `phase` protokollieren.
- Jeden Phasenwechsel melden: `python3 tools/metrics/workflow_state.py phase <P0…P7>`.
  Jede Schleifeniteration melden: `python3 tools/metrics/workflow_state.py iter <inner|hil|review|req> --result <pass|fail> --note "<kurz>" [--req <ID>]`.
  Exit-Code 3 = Budget erschöpft → Abschnitt „Eskalation" (E-STUCK oder E-BUDGET).
- Beenden nur über `workflow_state.py escalate|await|pause|done`. Sonst blockiert der Stop-Hook.
- Belege statt Behauptungen. Jede PASS-Aussage nennt Befehlsausgabe, Report oder Messdatei.
- Kontext sparen: lange Ausgaben filtern (`tail -n 40`, `grep -E "error|warning|FAIL"`) oder an Subagenten delegieren. Datenblätter und große Codebasen über `Explore` lesen lassen, nur die Antwort übernehmen.
- Unabhängige offene Fragen bündeln. Wenn ein Teil blockiert ist, die unabhängigen Teile weiterbearbeiten und danach gesammelt eskalieren.

## Phasenübersicht
| P | Phase | V-Modell-Gegenstück | Artefakt | Gate |
|---|---|---|---|---|
| P0 | Kontext | – | `.agent/state.json` | – |
| P1 | Requirements | ↔ P6 System-/HIL-Test | `docs/requirements/REQUIREMENTS.md` | **G1 Freigabe durch Nutzer (Pflicht)** |
| P2 | Architektur & Design | ↔ P5 Integration | `ARCHITECTURE.md`, ADRs, Header | G2 nur bei E-ARCH |
| P3 | Testdesign | ↔ P4/P5 Unit-Test | `tests/unit/…`, `hil-spec.md` | automatisch |
| P4 | Implementierung | – | Code in Inkrementen | innere Schleife |
| P5 | Host-Verifikation | Unit/Integration | `.agent/gates/latest.json` | G3 Gates PASS |
| P6 | HIL-Verifikation | System | `docs/verification/<task>/hil/*.md` | G4 alle T-HIL PASS |
| P7 | Review & Abschluss | – | Review, Traceability, Report, Commit | G5 keine Blocker |

Aufgabengröße in P0 einstufen. **S** (1 Modul, keine neue Schnittstelle): P2 ohne ADR, P3 vom Hauptagenten (Tests trotzdem vor dem Code). **M/L**: alle Schritte, P3 per `test-designer`.

## P0 – Kontext
1. `python3 tools/metrics/workflow_state.py init --task "<Ziel>" --mode <new|existing> --size <S|M|L> --session ${CLAUDE_SESSION_ID}`
2. `config/agent-config.json`, CLAUDE.md §8 und Skill `board-knowledge` lesen. Fehlendes Boardwissen, das die Aufgabe braucht → `Q-n` für G1.
3. Bestehendes Projekt ohne aktuelles `docs/architecture/AS-IS.md` → Skill `legacy-onboarding` (inkl. Baseline der Gates).
4. Hardware früh prüfen: je ein günstiger, lesender MCP-Aufruf an Debugger und Logic Analyzer (z. B. Zielstatus, Geräteliste). Fehler → als E-TOOL/E-HW notieren und mit G1 melden, P1–P5 trotzdem weiterführen.

## P1 – Requirements (Skill `requirements-ears`)
1. Requirements in EARS ableiten: `SYS-…` (beobachtbar an Pins/Schnittstellen, meist T-HIL) und `SWE-…` (Modulverhalten, T-UNIT), jeweils mit messbarem Akzeptanzkriterium.
2. Annahmen als `ASSUMPTION-n` mit vorgeschlagenem Default, offene Punkte als `Q-n`.
3. **G1**: dem Nutzer kompakt vorlegen – Tabelle (ID | Kurztext | Verifikation | Messgröße ± Toleranz | LA-Kanal), Annahmen, Fragen, bei `existing` die Auswirkungsanalyse aus AS-IS. Dann `workflow_state.py await --gate G1 --summary "<n> Requirements, <m> Fragen"` und auf Antwort warten.
4. Nach Antwort: `workflow_state.py approve --gate G1 --note "<Änderungen>"`, Status in der Datei auf `approved`. Änderungswünsche einarbeiten und erneut vorlegen (`iter req`).

## P2 – Architektur & Design (Skill `embedded-c-standard`)
1. Betroffene Module und Schichten bestimmen. Öffentliche Header (Signaturen, Typen, Doxygen mit `@req`) **vor** der Implementierung schreiben.
2. Festlegen und dokumentieren: Zustandsautomaten, Nebenläufigkeit (welche ISR/Task, Priorität, geteilte Daten), Zeitbudget, Ressourcenbudget (Flash/RAM/Stack), Fehlerbehandlung, sicherer Zustand.
3. **Neues Projekt**: `docs/architecture/ARCHITECTURE.md` und ADRs anlegen (Vorlagen in `embedded-c-standard/assets/`) – autonom, kein Gate.
4. **Bestehendes Projekt** – E-ARCH, wenn mindestens eines zutrifft:
   - neue Schicht oder Verschiebung von Verantwortung zwischen Schichten/Modulen
   - inkompatible Änderung einer öffentlichen Schnittstelle mit mehr als einem Nutzer
   - neue ISR oder RTOS-Task, geänderte Interrupt-/Task-Prioritäten, neue gemeinsam genutzte Ressource oder Sperre
   - Änderung von Speicherlayout (Linkerskript, Sections, Bootloader, DMA-Puffer), Clock-Tree, Power-Modi oder bereits belegtem Pin-Muxing
   - neue Fremdabhängigkeit oder SDK-/RTOS-Versionswechsel
   - Einführung eines zweiten Musters für etwas, das im Projekt schon einheitlich gelöst ist (z. B. Fehlerbehandlung, Logging)
   Trifft nichts zu: Entscheidung als „minor" im ADR notieren und weiter.

## P3 – Testdesign (vor der Implementierung)
1. M/L: an `test-designer` delegieren (Vorlage unten) mit Requirement-IDs, Pfaden der Header, Testframework, Ziel-Pfad. Er schreibt Host-Unit-Tests und `docs/verification/<task-id>/hil-spec.md`.
2. Rückgabe prüfen: jede approved SWE hat ≥ 1 Test inkl. Fehlerpfad, jede T-HIL-SYS hat eine Messvorschrift mit Kanal, Trigger, Abtastrate, Toleranz.
3. Meldet der `test-designer` nicht testbare Requirements → zurück zu P1 (E-REQ, falls Nutzerentscheidung nötig).
4. Tests des `test-designer` nur ändern, wenn sie nachweislich falsch sind. Begründung mit `iter review --note "test fix: …"` protokollieren.

## P4 – Implementierung (innere Schleife)
1. In kleinen Inkrementen arbeiten (ein Verhalten pro Inkrement). Neues Inkrement: `workflow_state.py increment --name "<Verhalten>"`.
2. Pro Inkrement: Code schreiben → Target- und Host-Build → zugehörige Unit-Tests → `iter inner --result …`.
3. Der PostToolUse-Hook meldet nach jeder Änderung Format- und clang-tidy-Befunde. Sofort beheben, nicht sammeln.
4. Gleiche Fehlersignatur zweimal hintereinander → Ansatz wechseln (neue Hypothese), nicht weiter justieren.
5. Budget `budgets.inner_per_increment` (Standard 6) pro Inkrement.

## P5 – Host-Verifikation (Skill `verify`)
1. `bash .claude/skills/verify/scripts/quality_gates.sh --changed` bis `overall: PASS`.
2. Coverage neuer/geänderter Zeilen: Zeilen ≥ 90 %, Zweige ≥ 80 % (Werte aus Config). Lücken mit Tests schließen. Reiner Registerzugriff in `hal/port/` ist von Host-Coverage ausgenommen und wird über HIL belegt.
3. Befunde beheben statt unterdrücken. Unterdrückung oder Regelabweichung → E-DEV.

## P6 – HIL-Verifikation (Skill `hil-verification`)
1. Formale Läufe an `hil-verifier` delegieren und auf das Ergebnis warten (Vorlage unten). Solange er läuft, keine eigenen Hardware-Aufrufe.
2. FAIL → Diagnose nach Abschnitt „Fehlersuche" (der Hauptagent darf den Debugger interaktiv nutzen), Fix über P4/P5, danach **alle** HIL-Tests der Aufgabe erneut (Regression). Jede Runde: `iter hil --result … --req <ID>`.
3. Budgets: `budgets.hil_total` (8) und `budgets.hil_per_requirement` (4).

## P7 – Review & Abschluss
1. An `code-reviewer` delegieren: Diff `base_ref..Arbeitsstand`, Requirement-IDs, Gate-Ergebnis. Blocker/Major beheben → betroffene Gates (und HIL, falls Verhalten berührt) erneut. `iter review`.
2. `python3 tools/trace/trace_check.py --require-hil --write` → `docs/verification/traceability.md`.
3. Bericht `docs/verification/<task-id>/REPORT.md`: Requirements mit Urteil und Beleg, Gates, Coverage, Abweichungen, offene Punkte, Metriken (`workflow_state.py summary`, `token_report.py --by-phase`), Lessons Learned:
   - neues Boardwissen → `board-knowledge/references/learned.md` als `UNVERIFIED` (ein Mensch übernimmt es in den Skill)
   - in diesem Task mehrfach aufgetretene Regelverstöße → als Kandidaten für die Top-Liste in CLAUDE.md §3 vorschlagen
4. Commit (kein Push), Nachricht im Format `feat(<modul>): <was> [SYS-…, SWE-…]`.
5. `python3 tools/metrics/workflow_state.py done` (prüft Gates, Aktualität und Traceability; Exit 4 = nicht erfüllt).

## Fehlersuche (hypothesengetrieben)
1. Beobachten: Symptome exakt erfassen (Messwerte, Register, Fehlercodes), noch nicht interpretieren.
2. Hypothese loggen: `workflow_state.py hypothesis --text "<Ursache X, weil Y>"`.
3. Ein Experiment wählen, das die Hypothese **widerlegen** kann: `read_peripheral`/`read_variable`, `run_until(<Funktion>)`, `fault_report`, Testpunkt-Pin toggeln, minimaler Testfall, Messung mit höherer Abtastrate.
4. Ergebnis: `workflow_state.py hypothesis --id H<n> --status confirmed|rejected`. Code erst ändern, wenn die Ursache bestätigt ist.
5. Hardware zuerst ausschließen, wenn: keine Aktivität auf allen Kanälen, falsche Pegel, sporadische Fehler ohne Codeänderung, Verhalten hängt von Berührung/Kabel ab → Setup-Validierung (Skill `hil-verification`), danach ggf. E-HW.
6. `budgets.hypotheses_per_symptom` (3) verworfene Hypothesen für dasselbe Symptom → E-STUCK.

## Eskalation
1. Protokollieren: `python3 tools/metrics/workflow_state.py escalate --category <E-…> --knowledge <K…> --summary "<ein Satz>"`
2. Nachricht an den Nutzer:
```
**Eskalation [E-…]** – <worum es geht, ein Satz>
Kontext: <Phase, Requirement-IDs, Dateien>
Bisher versucht / Evidenz: <Hypothesen + Ergebnis, Messwerte, Pfade>
Optionen: A) … (+/−)  B) … (+/−)  [C) …]
Empfehlung: <Option + Begründung>
Benötigt: <Entscheidung | Information | physische Handlung>
```
3. Nach der Antwort: `workflow_state.py resume --decision "<Kurzfassung>"` und weiter.

Kategorien: E-REQ, E-ARCH, E-STUCK, E-HW, E-SAFE, E-INFO, E-TOOL, E-BUDGET, E-DEV, E-LIC (Bedeutung: CLAUDE.md §5).
E-SAFE bei Schreibverbot (Hook-Meldung „Schreibverbot (config/protected-targets.json)“): nie umgehen, nie alternative Wege suchen (anderes Tool, Bash, Firmware, die das Register zur Laufzeit beschreibt). Option: Mensch führt die Aktion manuell aus oder das Requirement wird geändert.
Wissensbereich (`--knowledge`, für die Auswertung, was der Mensch beisteuern musste):
K1 Domäne/Anforderungen · K2 Architektur/Design · K3 Hardware/Elektrik/Messaufbau · K4 MCU-/Plattform-Spezifika (Clock, Errata, SDK) · K5 Protokolle/externe Bausteine/Datenblätter · K6 Debugging-/Messstrategie · K7 Toolchain/Infrastruktur/MCP · K8 Normen/Qualität/Safety/Lizenz · K9 Prozess/Priorisierung/Budget.

Keine Eskalation nötig für: Implementierungsdetails, Benennung, zusätzliche Tests, Refactoring im ohnehin geänderten Modul, Wahl zwischen gleichwertigen lokalen Lösungen. Diese Entscheidungen im ADR oder Report notieren.

## Delegationsvorlage für Subagenten
Jede Delegation enthält: **Ziel** · **Eingaben** (Pfade, IDs, ELF + Git-Hash) · **Grenzen** (was nicht angefasst wird) · **Ausgabeformat** · **Abbruchkriterium**. Subagenten sehen den Chatverlauf nicht – alles Nötige explizit übergeben.
Beispiel `hil-verifier`: „Verifiziere SYS-010, SYS-011 gemäß `docs/verification/T-0042/hil-spec.md` mit ELF `build/target/firmware.elf` (git a1b2c3d). Schreibe je Requirement einen Report nach `docs/verification/T-0042/hil/`. Ändere keinen Code. Antworte mit Tabelle ID | Messwert | Soll ± Tol | Urteil | Report-Pfad und bei FAIL mit den Beobachtungen ohne Fix-Vorschlag im Code."

## Zustandsdateien
`.agent/state.json` (Status, Zähler, Hypothesen, Eskalationen) · `.agent/events.jsonl` (append-only, Hooks + Workflow) · `.agent/gates/latest.json` · `docs/verification/<task-id>/` (Spezifikationen, Reports, Captures).
