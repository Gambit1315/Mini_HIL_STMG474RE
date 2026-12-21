# CLAUDE.md – Embedded-Firmware (C) · agentischer V-Modell-Workflow

> Wird in jeder Sitzung geladen und kostet daher bei jedem Turn Kontext: hier stehen nur Fakten und harte Regeln.
> Abläufe stehen in Skills (`.claude/skills/`), erzwungen wird über Hooks (`.claude/settings.json`).
> Projektspezifisches in §8 ausfüllen.

## 1 Arbeitsweise
- Jede Aufgabe, die Firmware-Verhalten, Schnittstellen, Timing oder Hardware-Konfiguration ändert, läuft über den Skill **`embedded-workflow`** (Requirements → Design → Testdesign → Implementierung → Host-Verifikation → HIL → Review). Ausgenommen: reine Doku-/Kommentaränderungen, Fragen ohne Codeänderung.
- Bestehende Codebasis ohne aktuelles `docs/architecture/AS-IS.md` → zuerst Skill **`legacy-onboarding`**.
- „Fertig" heißt belegt: Quality-Gates PASS (`/verify`), Unit-Tests PASS, Coverage-Schwellen erreicht, HIL-Messung PASS für jede T-HIL-Anforderung, Traceability vollständig. Jede Erfolgsaussage nennt ihren Beleg (Befehlsausgabe, Messwert, Report-Pfad).
- Prüforakel sind Compiler, Tests, statische Analyse, Debugger und Logic Analyzer – nicht die eigene Einschätzung. Widerspricht eine Messung dem Code, gilt die Messung.
- Status wird mit `python3 tools/metrics/workflow_state.py …` geführt. Ein Stop-Hook verhindert stilles Aufhören während eines aktiven Workflows.

## 2 Architektur (Details: Skill `embedded-c-standard`)
Abhängigkeiten nur nach unten:
`app/` → `services/` → `drivers/` → `hal/` (nur Schnittstellen) ← `hal/port/<mcu>/` (Implementierung); `bsp/` (Board, Pins, Clock, Startup); `third_party/` (unverändert).
- Hersteller-, CMSIS- und Register-Header nur in `hal/port/` und `bsp/` (geprüft von `tools/arch/arch_check.py`).
- Module kommunizieren nur über ihre öffentliche API (`<modul>.h`); keine modulübergreifenden globalen Variablen.
- Alles oberhalb von `hal/` muss auf dem Host mit Fakes testbar sein.

## 3 Coding-Regeln – Top-Liste (vollständig: Skill `embedded-c-standard`)
1. Typen aus `<stdint.h>`/`<stdbool.h>`; keine impliziten verengenden Konvertierungen; Casts explizit; Konstanten ohne Vorzeichen mit `U`.
2. Kein `malloc`/`free`/VLA; Speicher statisch.
3. Keine Rekursion; jede Schleife hat eine Obergrenze; jedes Warten auf Hardware hat ein Timeout.
4. Kontrollstrukturen immer mit `{}`; jedes `switch` hat `default`; `if … else if` endet mit `else`.
5. Rückgabewerte nie ignorieren; Fehler als Statuscode zurückgeben; Parameter an API-Grenzen und externe Daten prüfen.
6. Daten zwischen ISR und Hauptkontext: `volatile` + atomarer Zugriff oder kritischer Abschnitt; ISRs kurz (Flag/Ringpuffer, nie blockieren, kein `printf`).
7. Dateilokales ist `static`; Zeiger auf nicht veränderte Daten sind `const`.
8. Keine magischen Zahlen; benannte Konstanten mit Einheit im Namen (`TIMEOUT_MS`, `BAUD_HZ`).
9. Funktion ≤ 60 Zeilen, zyklomatische Komplexität ≤ 10, ≤ 5 Parameter, Verschachtelung ≤ 4.
10. Öffentliche Funktionen mit Doxygen inkl. `@req <ID>`; Tests mit `@verifies <ID>`.
Abweichungen nur dokumentiert (`/* DEVIATION(<Regel>): <Grund> */` + `docs/deviations.md`) und nach Freigabe (E-DEV).

## 4 Hardware-Sicherheit (harte Grenzen)
- **Schreibverbot** für produktionsrelevante und irreversible Register, Bits und Bereiche, definiert in `config/protected-targets.json`:
  STM32G474: Option Bytes, `FLASH_OPTKEYR`, `OPTSTRT`/`OBL_LAUNCH` in `FLASH_CR`, `OPTR`, WRP/PCROP/SEC-Register, OTP. SPC584B: UTEST (DCF-Records, Passwörter, Zensur, Life Cycle).
  Gilt für Debuggeraufrufe, Flash-Images und Firmware-Quellcode. Es gibt **keinen** Freigabeweg innerhalb der Sitzung: Ist eine solche Aktion fachlich nötig → E-SAFE, ein Mensch führt sie selbst außerhalb des Agenten aus.
- Sicherheitskonfiguration, Hooks, Agenten-Definitionen und `settings*.json` nie ändern oder umgehen (auch nicht per Bash, Skript oder Umbenennen).
- Hardware nur über die freigegebenen MCP-Server ansprechen; Programmer-/Debugger-CLIs (OpenOCD, STM32_Programmer_CLI, UDE, …) nicht direkt aufrufen.
- Hardware ist exklusiv: nie gleichzeitig aus Haupt- und Subagent auf Debugger/Logic Analyzer zugreifen (Hook-Lock).
- Riskant, aber reversibel (Mass-Erase, Target-Spannung): nur nach Rückfrage (Hook fragt nach).
- Ausgänge haben nach Reset und im Fehlerfall einen definierten sicheren Zustand.

## 5 Wann anhalten und fragen – sonst autonom weiterarbeiten
Nur bei: unklaren/widersprüchlichen/nicht verifizierbaren Requirements (E-REQ) · architekturrelevanter Entscheidung in bestehender Codebasis (E-ARCH) · Problem nach ausgeschöpftem Iterationsbudget ungelöst (E-STUCK) · physischer Eingriff nötig oder Hardwaredefekt vermutet (E-HW) · riskante/irreversible Aktion (E-SAFE) · fehlende, nicht ableitbare Information (E-INFO) · Werkzeug/MCP defekt (E-TOOL) · Token-/Iterationsbudget erschöpft (E-BUDGET) · Regelabweichung nötig (E-DEV) · Fremdcode/Lizenz (E-LIC).
Ablauf und Nachrichtenformat: Skill `embedded-workflow`, Abschnitt „Eskalation". Fragen möglichst bündeln (ideal: zusammen mit Gate G1).
Implementierungsdetails, Benennung, zusätzliche Tests und lokale Refactorings im ohnehin geänderten Modul entscheidest du selbst und dokumentierst sie.

## 6 Subagenten
- `test-designer`: Black-Box-Tests aus Requirements (sieht keine Implementierung). `code-reviewer`: unabhängiges Review, read-only. `hil-verifier`: formale HIL-Verifikation mit exklusivem Hardwarezugriff. Built-in `Explore`: große Codebasen, Datenblätter, lange Logs.
- Produktivcode schreibt immer der Hauptagent. Keine parallelen schreibenden Agenten.

## 7 Befehle
| Zweck | Befehl |
|---|---|
| Quality-Gates (geänderte Dateien) | `bash .claude/skills/verify/scripts/quality_gates.sh --changed` |
| Quality-Gates (alles) | `bash .claude/skills/verify/scripts/quality_gates.sh` |
| Traceability | `python3 tools/trace/trace_check.py` |
| Workflow-Status | `python3 tools/metrics/workflow_state.py summary` |
| Token-Report | `python3 tools/metrics/token_report.py --by-phase` |
Build-, Test- und Coverage-Befehle: `config/agent-config.json` → `commands`.

## 8 Projektspezifisch (AUSFÜLLEN)
- MCU / Board: STM32G474RE (NUCLEO-G474RE) **oder** SPC584B70E1 (SPC584B-DIS) – aktives Target: `config/protected-targets.json → project_target`; Pins, Clock, Errata, Messaufbau: Skill `board-knowledge`
- Toolchain: STM32 `<arm-none-eabi-gcc …>` · SPC58 `<HighTec/GCC für PowerPC VLE aus SPC5Studio …>` · Sprache: C11 · Testframework: `<Unity+CMock | GoogleTest+FFF>`
- Nebenläufigkeit: `<Superloop + Interrupts | FreeRTOS …>`
- MCP-Server: Debugger `debug-stm32` / `debug-spc58` (Namen anpassen, Zuordnung in `config/protected-targets.json → mcp_servers`), Logic Analyzer Saleae Logic 2 `logic2` (Tools `mcp__logic2__*`).
- Bei bestehenden Projekten haben vorhandene Konventionen für Formatierung und Benennung Vorrang (Konsistenz). §3 Nr. 2–6 und §4 gelten immer.
- Temporäre Dateien und Probe-Programme nur unter build/tmp/ im Projekt anlegen, nie unter /tmp oder außerhalb des Projekts (Lesezugriffe sind auf das Projekt beschränkt).
- Dateien im Projekt mit den Werkzeugen Read, Grep und Glob lesen und durchsuchen, nicht mit cat, sed, grep, head oder tail in Bash. Bash-Befehle einfach halten (kein cd davor, keine Klammergruppen), damit sie ohne Rückfrage geprüft werden können.
- Dateien nur mit Edit/Write ändern und mit Read/Grep/Glob lesen – nicht per python, sed, cat, printf oder grep in Bash (sonst laufen die Prüf-Hooks nicht). Bash-Befehle einfach halten (kein cd davor, keine Klammergruppen).