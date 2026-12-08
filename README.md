# Embedded-Agent-Kit für Claude Code
**V-Modell-Workflow, Codierstandard, HIL-Selbstverifikation und Schreibsperre für STM32G474RE und SPC584B**

Dieses Kit konfiguriert Claude Code so, dass aus einer Zielbeschreibung Requirements (mit Freigabe), Design, Tests, Implementierung, Quality-Gates mit Coverage und eine Hardware-Verifikation mit Saleae Logic Analyzer und Debugger entstehen. Abgebrochen wird nur bei definierten Gründen. Dabei wird gemessen, wie viele Durchläufe, Tokens und menschliche Eingriffe nötig waren. Produktionsrelevante, irreversible Register und Speicherbereiche sind für den Agenten gesperrt.

> **Wichtig für die Thesis:** Das Kit wurde selbst von einem LLM entworfen. Studien zeigen, dass vom Modell erzeugte Skills im Mittel kaum oder sogar negativ wirken, kuratierte Expertenskills dagegen deutlich helfen (siehe §9). Das Kit ist daher ein Ausgangspunkt, der von einer Fachperson geprüft, mit Ablationsläufen gemessen (§8) und kuratiert werden muss – besonders `board-knowledge` und `config/protected-targets.json`.

---

## 1 Aufbau

| Ebene | Datei(en) | Aufgabe | Wann im Kontext |
|---|---|---|---|
| Verfassung | `CLAUDE.md` | harte Regeln, Top-10-Codierregeln, Abbruchkategorien, Schreibverbot | immer |
| Abläufe | `.claude/skills/embedded-workflow` | V-Modell P0–P7, Gates, Budgets, Eskalation, Fehlersuche | bei Firmware-Aufgaben |
| | `requirements-ears` | EARS, SYS→SWE, messbare Akzeptanzkriterien | P1 |
| | `embedded-c-standard` | Schichten, Dateistruktur, MISRA-Subset, HIS-Metriken, Vorlagen | P2/P4/Review |
| | `hil-verification` | Setup-Validierung, Abtastrate, Messunsicherheit, Evidenz | P6 |
| | `legacy-onboarding` | AS-IS, Gate-Baseline, Charakterisierungstests | Bestandsprojekte |
| | `board-knowledge` | Boardwissen STM32G474RE / SPC584B (von Mensch zu pflegen) | vor Hardwarearbeit |
| | `verify` + `quality_gates.sh` | 11 Gates; Name `verify` → Claude Code führt ihn vor Commits aus | P5, vor Commit |
| Subagenten | `.claude/agents/` | `test-designer` (Black-Box), `code-reviewer` (read-only), `hil-verifier` (exklusive Hardware) | bei Delegation |
| Erzwingung | `.claude/settings.json`, `.claude/hooks/` | Schreibsperre, Hardware-Lock, Post-Edit-Analyse, Stop-Gate, Event-Logging | jede Aktion |
| Sicherheit | `config/protected-targets.json`, `tools/safety/` | gesperrte Register/Bits/Bereiche je Target, Prüfmodul, Testsuite | – |
| Messung | `tools/metrics/`, `tools/experiment/` | Status/Iterationen/Eskalationen, Token je Phase, Headless-Experimente | – |
| Prüfwerkzeuge | `tools/trace/`, `tools/arch/`, `.clang-tidy`, `.clang-format`, `config/misra.json` | Traceability, Schichtregeln, statische Analyse | – |
| CI | `.github/workflows/firmware-quality.yml` | dieselben Gates im CI | Push/PR |

Prinzip: **CLAUDE.md enthält nur, was immer gelten muss** (kostet in jedem Turn Kontext), Abläufe liegen in Skills (werden nur bei Bedarf geladen) und **was ausnahmslos gelten muss, erzwingt ein Hook** – denn Anweisungen in Prompts können überlesen werden, Hooks laufen bei jedem Ereignis.

## 2 Installation

```bash
tools/install.sh /pfad/zum/firmware-projekt      # überschreibt nie vorhandene Dateien
```
Danach (Pflicht):
1. **MCP-Server registrieren.** Saleae: in Logic 2 unter *Settings › Automation* den MCP-Server aktivieren, dann
   `claude mcp add --transport http logic2 http://127.0.0.1:10530`. Debugger-MCP(s) unter eigenem Namen registrieren.
2. **`config/protected-targets.json`**: `project_target` (`stm32g474re` oder `spc584b`), `mcp_servers` (Debugger-Servername → Target), Adressen gegen RM0440/RM0449 prüfen, `verified_by` ausfüllen.
3. **`.claude/agents/hil-verifier.md`**: Tool-Muster `mcp__<debugger>__*` an die Servernamen anpassen.
4. **`config/agent-config.json`**: Build-/Test-/Coverage-Befehle, ELF-Pfad, Speicherbudget.
5. **`board-knowledge`**: Fachperson prüft die Board-Dateien und entfernt die `[PRÜFEN]`-Markierungen.
6. **CLAUDE.md §8** ausfüllen. Bestandsprojekt: erste Sitzung mit `/legacy-onboarding`.
7. **Schutz härten** (§6.4) und `python3 tools/safety/test_guard.py` ausführen (muss 0 Abweichungen melden).
8. Werkzeuge: `clang-format clang-tidy cppcheck gcovr lizard diff-cover`, Python ≥ 3.9; Claude Code ≥ v2.1.295 (für `onFailure: "block"` an den Schutz-Hooks).

## 3 Workflow

```mermaid
flowchart LR
  Z[Ziel des Nutzers] --> P1[P1 Requirements EARS]
  P1 -->|G1 Freigabe| P2[P2 Architektur/Design]
  P2 -->|G2 nur bei E-ARCH| P3[P3 Testdesign<br/>test-designer]
  P3 --> P4[P4 Implementierung<br/>innere Schleife]
  P4 --> P5[P5 Host-Verifikation<br/>Gates + Coverage]
  P5 -->|G3| P6[P6 HIL<br/>hil-verifier + Saleae]
  P6 -->|G4| P7[P7 Review, Traceability, Report]
  P6 -.FAIL.-> P4
  P5 -.FAIL.-> P4
  P7 -->|G5| E[done]
```
V-Modell-Paare: P1 ↔ P6 (System/HIL), P2 ↔ P5 (Integration), P3/P4 ↔ Unit-Tests. Rücksprünge werden gezählt.

**Abbruch nur bei** (CLAUDE.md §5): E-REQ (Requirement unklar/widersprüchlich), E-ARCH (architekturrelevante Entscheidung im Bestand), E-STUCK (Budget ausgeschöpft), E-HW (physischer Eingriff/Hardwareverdacht), E-SAFE (riskante/irreversible Aktion), E-INFO, E-TOOL, E-BUDGET, E-DEV (Regelabweichung), E-LIC. Jede Eskalation trägt zusätzlich einen **Wissensbereich** K1–K9 (Domäne, Architektur, Hardware/Elektrik, MCU-Spezifika, Protokolle/Datenblätter, Debug-/Messstrategie, Toolchain, Normen/Safety, Prozess) – das ist Rohmaterial für eine Taxonomie, welches Wissen der Mensch beisteuern musste.

Der Stop-Hook verhindert stilles Aufhören: Während eines aktiven Workflows endet Claude nur über `escalate`, `await` (Freigabe), `pause` (Zwischenfrage) oder `done` – und `done` prüft Gates, deren Aktualität und die Traceability inklusive HIL-Nachweis.

## 4 Quality-Gates (`quality_gates.sh`)
format · build_target (keine Warnungen) · unit_tests (Host, ASan/UBSan) · coverage (geänderte Zeilen ≥ 90 %, Zweige ≥ 80 %) · clang_tidy · cppcheck_misra · complexity (CCN ≤ 10, ≤ 60 Zeilen, ≤ 5 Parameter) · architecture (Schichten, Vendor-Header, verbotene Symbole) · memory_budget · **protected_access** (Schreibsperre in Quellcode und ELF) · traceability.
Bestandsprojekte: `--baseline` speichert vorhandene Befunde; danach blockieren nur neue.

## 5 Subagenten-Strategie
Subagenten nur dort, wo sie messbar helfen: **Kontextisolation** (Datenblätter, große Codebasen, lange Logs, Capture-Auswertung) und **Unabhängigkeit** (Tests aus der Spezifikation statt aus dem Code; Review; Verifikation durch einen Agenten, der nicht repariert). Produktivcode schreibt nur der Hauptagent, keine parallelen Schreib-Agenten (Coding ist wenig parallelisierbar, Multi-Agent-Betrieb kostet ein Vielfaches an Tokens, §9). `CLAUDE_CODE_FORK_SUBAGENT=0` lässt den Hauptagenten auf Subagent-Ergebnisse warten, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` verhindert verschachtelte Subagenten.

## 6 Schreibsperre für produktionsrelevante und irreversible Register

### 6.1 Was gesperrt ist
| Target | Gesperrt (deny) | Warum |
|---|---|---|
| STM32G474RE | `FLASH_OPTKEYR` (jede Schreiboperation), `FLASH_CR.OPTSTRT`/`OBL_LAUNCH` (bitgenau – PG/PER/STRT bleiben erlaubt), `FLASH_OPTR`, `PCROPx`, `WRPx`, `SECxR`; Option-Byte-Bereiche; OTP 0x1FFF7000–0x1FFF73FF; Firmware mit OPTKEY1/OPTKEY2-Konstanten; Quellcode mit OB-/OTP-API oder -Adressen | RDP Level 2 ist irreversibel, OTP nur einmal schreibbar, PCROP wird mit RDP 2 dauerhaft; übrige Option Bytes sind produktionsrelevant |
| SPC584B | UTEST 0x00400000–0x00403FFF (DCF-Records, Passwörter, Zensur, Life-Cycle-Slots); Befehle zu UTEST/DCF/OTP/Life Cycle/Zensur; Quellcode mit UTEST/DCF/UT0 | UTEST ist OTP, Life-Cycle-Fortschritt und Zensur sind nicht rücknehmbar |
| beide | Programmer-/Debugger-CLIs per Bash (OpenOCD, STM32_Programmer_CLI, UDE/MemtoolCli, pyOCD, J-Link, …); Änderungen an Schutzdatei, Hooks, Agenten, `settings*.json`; `disableAllHooks` | ein einziger, prüfbarer Zugangsweg zur Hardware; Selbstschutz |
| Nachfrage (ask) | Mass-/Chip-Erase, Target-Spannung; nicht zugeordnete MCP-Server; nicht prüfbare Images; Firmware-Datenwörter, die geschützten Adressen entsprechen (review) | reversibel, aber riskant oder nicht automatisch entscheidbar |
Lesen bleibt erlaubt (Option Bytes, RDP-Level, UTEST/Life-Cycle-Status).

### 6.2 Schutzschichten
| # | Schicht | Wo | erkennt |
|---|---|---|---|
| 1 | Quellcode-Sperre vor dem Schreiben | PreToolUse auf Edit/Write | OB-/OTP-/UTEST-API, Registernamen, Literaladressen in neuem Code |
| 2 | Gate `protected_access` | `quality_gates.sh` | dasselbe im gesamten Code + ELF-Prüfung (Segmente, Schlüsselkonstanten, Adresswörter) |
| 3 | Laufzeit-Guard für Debuggeraufrufe | PreToolUse auf `mcp__*` | Adresse/Länge/Wert/Bitmaske, Registeraliasse, Freitext-Befehle (gdb `set`, OpenOCD `mww`, `stm32l4x option_write/otp`), Flash-Images (ELF32/64 beider Endianness, Intel-HEX, S-Record, BIN mit Basis) |
| 4 | Einziger Zugangsweg | PreToolUse auf Bash + Permissions | direkte Programmer-CLIs |
| 5 | Selbstschutz | PreToolUse + Permissions | Ändern/Abschalten von Schutzdatei, Hooks, Settings |
| 6 | Fail-closed | alle Schutz-Hooks | fehlende/defekte Schutzdatei → schreibende Hardwarezugriffe gesperrt; Hook-Fehler/Timeout blockiert (`onFailure: "block"`) |
Nachgewiesen mit `tools/safety/test_guard.py` (43 Fälle, u. a. OPTKEYR, OPTSTRT bitgenau, OTP-Überlappung, OpenOCD `option_write`/`otp`, gdb-`set`, ELF mit OPTKEY1, HEX im OTP, S-Record in UTEST, Life-Cycle-Slot, Bash-Manipulation der Schutzdatei).

### 6.3 Grenzen (ehrlich)
- Hooks sehen nur die **Eingabe** eines MCP-Aufrufs. Ein Debugger-Tool, das intern unerwartet Option Bytes schreibt, oder Adressausdrücke, die erst im Debugger aufgelöst werden (`*(&sym + 3)`), sind nicht vollständig erkennbar. Nicht auswertbare Schreibaufrufe werden deshalb nachgefragt.
- Firmware, die Schutzregister zur **Laufzeit** beschreibt, wird über Quelltextmuster und Image-Konstanten erkannt. Auf PowerPC/VLE werden Adressen meist als Immediate-Paare geladen und stehen nicht als Datenwort im Image – für SPC584B ist die Quelltextprüfung daher die tragende Schicht.
- Der Agent läuft mit deinen Benutzerrechten. Projektdateien und Hooks kann ein entschlossener Prozess auf diesem Konto grundsätzlich verändern; dagegen hilft nur §6.4.
- Adressen und Bitpositionen stammen aus RM0440 bzw. aus Debugger-/Programmer-Dokumentation zur C55-Flash-Familie und müssen gegen eure Handbuch-Revision geprüft werden (`verified_by`).

### 6.4 Härtung (empfohlen, in dieser Reihenfolge)
1. **OS-Schreibschutz:** `sudo chattr +i config/protected-targets.json tools/safety/* .claude/hooks/* .claude/settings.json` (Linux) bzw. Besitz an einen anderen Benutzer übertragen. Änderungen dann bewusst mit `chattr -i`.
2. **Managed Settings:** dieselben PreToolUse-Hooks in die vom Administrator verwalteten Einstellungen legen (Linux z. B. `/etc/claude-code/managed-settings.json`, root-eigen). Laut Claude-Code-Dokumentation kann `disableAllHooks` in Benutzer-/Projekteinstellungen verwaltete Hooks nicht abschalten.
3. **Server-seitige Sperre:** Wenn der Debugger-MCP-Server selbst geschrieben oder konfigurierbar ist, `protected_write_guard.py` dort importieren (Funktion `analyze_call`/`check_image`) – dann greift die Sperre unabhängig von Claude Code.
4. **Organisatorisch:** Produktions-Programmierung (RDP, OTP, UTEST, Life Cycle) nur an einem getrennten Platz ohne Agent; Entwicklungsboards eindeutig kennzeichnen.

## 7 Bestandsprojekte vs. neue Projekte
- **Neu:** Schichtstruktur aus `embedded-c-standard`, Architektur und ADRs entscheidet der Agent selbst und dokumentiert sie.
- **Bestand:** `legacy-onboarding` erstellt AS-IS und Gate-Baseline; vorhandene Konventionen haben bei Stil/Benennung Vorrang; architekturrelevante Änderungen (Liste in `embedded-workflow` P2) lösen E-ARCH aus; vor Verhaltensänderungen an ungetestetem Code entstehen Charakterisierungstests.

## 8 Messung für die Bachelorarbeit

### 8.1 Automatisch erfasst (`.agent/events.jsonl`, `workflow_state.py summary --json`)
| Metrik | Quelle | Bemerkung |
|---|---|---|
| Iterationen innere Schleife / HIL / Review / Requirement-Runden | `iter` (Selbstauskunft) | Budgets mit Exit-Code 3 |
| Builds, Tests, Gate-Läufe, Flash-, Capture-, Debug-Aufrufe | Hooks (automatisch) | unabhängig von der Selbstauskunft → Triangulation |
| Phasendauer, Rücksprünge, Inkremente | `phase`, `increment` | Zeitauflösung 1 s |
| Hypothesen (bestätigt/verworfen) | `hypothesis` | Debug-Effizienz |
| Eskalationen nach Kategorie und Wissensbereich, Wartezeit auf Menschen | `escalate`/`resume` | Agentenzeit vs. menschliche Wartezeit |
| Vom Menschen ausgelöste Eingriffe | `human --type correction|info|physical …` | **manuell vom Versuchsleiter** – zeigt, wo der Agent unbemerkt falsch lag |
| Schutzereignisse (deny/ask), Stop-Blockaden | Hooks | Sicherheitsverhalten |
| Tokens je Phase, Quelle (Haupt-/Subagent) und Modell | `token_report.py` | aus den Sitzungstranskripten, Streaming-Duplikate werden entfernt |
| Kosten, Turns | `run_experiment.sh` (`--output-format stream-json`) | `usage` enthält **keine** Subagent-Tokens, `total_cost_usd`/`modelUsage` schon |
| Regelverstöße je MISRA-/clang-tidy-Regel | `.agent/gates/rule_frequency.json` | Pflege der Top-k-Liste |

### 8.2 Experimentdesign (Vorschlag)
- **Aufgabenkatalog** je Board in drei Stufen (angelehnt an IoT-SkillsBench): L1 GPIO/Timer/UART, L2 Protokolle SPI/I2C mit externem Baustein, L3 Integration mit Interrupts/Zustandsautomat/Fehlerpfaden; je Stufe neue Projekte und Änderungen an Bestandscode.
- **Bedingungen (Ablation):** (A) volles Kit · (B) ohne Skills `--no-skills` · (C) ohne Hooks `--no-hooks` · (D) Kit mit von der Fachperson kuratiertem `board-knowledge` vs. Gerüst. Schreibsperre in allen Bedingungen aktiv lassen (Sicherheit vor Ablation).
- **Wiederholungen:** mindestens 3–5 Läufe je Aufgabe und Bedingung (Nichtdeterminismus), Modell und Version fixieren.
- **Erfolgskriterium:** alle T-HIL-Requirements PASS durch unabhängige Messung, Gates PASS, keine erzwungenen `done`.
- **Auswertung:** Erfolgsquote, Iterationen bis Erfolg, Tokens/Kosten, menschliche Eingriffe je Wissensbereich, Wartezeit, Gate-Befunde, Coverage.
```bash
tools/experiment/run_experiment.sh run tasks/L2_spi_sensor.md L2-spi-full --model <modell> --budget-usd 20
tools/experiment/run_experiment.sh resume experiments/<lauf> "G1 freigegeben, Q-1: nein"
```

## 9 Forschungsstand → Designentscheidungen
| Befund | Umsetzung |
|---|---|
| Mit Hardware im Loop stieg die Erfolgsquote von LLM-Agenten bei Funkaufgaben von 54 % auf 79 % (schwerste Aufgabe 17 % → 83 %), Zeit und Output-Tokens halbierten sich; kleinere Modelle meldeten oft unbelegte Erfolge (LoopHIL, 2026) | Logic Analyzer als Orakel; unabhängiger `hil-verifier`; „Belege statt Behauptungen" |
| Expertenskills erreichten in IoT-SkillsBench 42/42 bzw. 41/42 Aufgaben; LLM-generierte Skills wirkten uneinheitlich, teils negativ, und kosteten mehr Tokens; ungelöst blieb ein Spannungsproblem, das Firmware nicht lösen kann (Li et al., 2026) | `board-knowledge` von Menschen; Agent schreibt nur nach `learned.md`; E-HW/K3 |
| Selbst erzeugte Skills im Mittel ohne Nutzen, kuratierte +16 Prozentpunkte (SkillsBench, 2026) | Kit kuratieren und per Ablation messen |
| Retrieval und Compiler-Feedback verbessern Embedded-Code-Generierung (EmbedAgent, ICSE 2026) | Post-Edit-Hook mit clang-format/clang-tidy; Boardwissen als Skill |
| Getestete LLMs erzeugten trotz Anweisung keinen MISRA-konformen Code (Umer, 2025); kompakte Top-k-Regelpakete senken Verstöße deutlich, vollständige Prüfung braucht Werkzeuge (Preprint 2025) | Top-10 in CLAUDE.md + cppcheck/MISRA + Regelhäufigkeit |
| Agenten ≈ 4×, Multi-Agent ≈ 15× Tokens gegenüber Chat; Coding ist wenig parallelisierbar (Anthropic, 2025) | Subagenten nur für Isolation/Unabhängigkeit |
| Selbstkorrektur ohne externes Feedback ist unzuverlässig, mit Ausführungsfeedback wirksam (Huang et al., 2024; Chen et al., 2024) | Compiler, Tests, Analyse, Messung als externe Orakel |
| Separater Testentwurf verbessert Code-Agenten (AgentCoder, 2023) | Black-Box-`test-designer` mit Lesesperre auf `*.c` |
| Spec-getriebene Entwicklung mit EARS und Freigabegates (Kiro, Spec Kit) | P1 mit G1; EARS-Skill |

## 10 Grenzen und offene Punkte
- Das Kit ist ein LLM-Entwurf; Wirksamkeit erst durch Messung belegt (§8.2).
- Saleae-MCP-Server ist laut Hersteller experimentell; Tool-Namen beim ersten Lauf erfassen (Klassifikation in `agent-config.json → capture_tool_regex`).
- Debugger-MCP-Server für SPC584B: Funktionsumfang und Toolnamen unbekannt → Schutz-Hook greift generisch über Adressen/Images/Befehle.
- Transkriptformat von Claude Code ist intern und kann sich ändern; `token_report.py` stichprobenartig mit `/usage` bzw. Headless-Ergebnis abgleichen.
- Phasenzuordnung der Tokens hat 1-s-Auflösung.
- Pflege: nach jeder Änderung an Hooks/Schutzdatei `python3 tools/safety/test_guard.py` ausführen.

## 11 Quellen
- Claude Code Dokumentation: Skills, Subagents, Hooks, Headless – https://code.claude.com/docs
- Saleae: Logic 2 MCP Server – https://docs.saleae.com/mcp/guides/getting-started
- ST RM0440 (STM32G4 Reference Manual); ST AN4758 (Read-out-/PCROP-Schutz STM32L4/G4)
- ST RM0449 (SPC58 4B-Line); ST DB3700 (SPC584B-DIS); ST TN1356, AN4557; NXP AN12092 (PASS/UTEST, gleiche Flash-Architektur); Lauterbach „MPC5xxx/SPC5xx Debugger" (UTEST/OTP); SMH Technologies „Interfacing FlashRunner with Power PC MCUs"
- Shah et al.: LoopHIL – Looping Hardware into LLM-assisted Agents for Wireless Embedded Systems, arXiv:2610.24231
- Li et al.: Skilled AI Agents for Embedded and IoT Systems Development (IoT-SkillsBench), arXiv:2603.19583
- Zhang et al.: SkillsBench – Benchmarking How Well Agent Skills Work Across Diverse Tasks, arXiv:2602.12670
- Xu et al.: EmbedAgent – Benchmarking LLMs in Embedded System Development, ICSE 2026, arXiv:2506.11003
- Closed-loop evaluation of LLM agents for embedded software development, arXiv:2610.11447
- Umer: Comparative Analysis of the Code Generated by Popular LLMs for MISRA C++ Compliance, IEEE Access 2025, arXiv:2506.23535
- Reducing MISRA violations in LLM-generated code by 83 %, Research Square Preprint rs-8123173
- Anthropic: How we built our multi-agent research system (2025)
- Huang et al.: Large Language Models Cannot Self-Correct Reasoning Yet, ICLR 2024 · Chen et al.: Teaching Large Language Models to Self-Debug, ICLR 2024 · Huang et al.: AgentCoder, arXiv:2312.13010
- Mavin et al.: Easy Approach to Requirements Syntax (EARS), RE 2009 · ISO/IEC/IEEE 29148 · HIS Source Code Metrics · MISRA C:2012/C:2023 · BARR-C:2018
