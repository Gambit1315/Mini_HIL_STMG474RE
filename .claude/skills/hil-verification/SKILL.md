---
name: hil-verification
description: Protokoll für Hardware-in-the-Loop-Verifikation von Firmware mit Debugger-MCP (flashen, Reset, Register/Variablen lesen, Fault-Analyse) und Logic-Analyzer-MCP (Capture, Trigger, Protokolldecoder UART/SPI/I2C, Timing-Messung). Enthält Setup-Validierung, Wahl von Abtastrate und Messdauer, Messunsicherheit, PASS/FAIL-Bewertung, Evidenz-Reports und Fehlerdiagnose. Verwende ihn immer, wenn Firmware auf echter Hardware geprüft, gemessen, geflasht oder debuggt wird oder ein Requirement mit Verifikation T-HIL belegt werden soll.
---

# HIL-Verifikation

Rezepte für typische Messungen: `references/measurement-recipes.md`. Vorlagen: `assets/HIL-SPEC.template.md`, `assets/HIL-REPORT.template.md`.
MCP-Servernamen, Kanalbelegung und Grenzwerte: `config/agent-config.json`, `config/protected-targets.json` und Skill `board-knowledge`.

**Saleae Logic 2 (MCP-Server `logic2`)**: Logic 2 muss laufen, MCP-Server in Settings › Automation aktiviert (Standard `http://127.0.0.1:10530`). Laut Saleae experimentell; unterstützt Logic 8, Logic Pro 8, Logic Pro 16. Die exakten Tool-Namen beim ersten Lauf aus der Toolliste übernehmen und in `board-knowledge/references/learned.md` notieren. Bei Geräten mit fester Schwelle (Logic 8) die I/O-Spannung des Targets beachten (SPC584B-DIS ggf. 5 V).

## Grundsätze
1. **Die Messung ist das Orakel.** Ein T-HIL-Requirement gilt nur mit Messreport als bestanden – nicht wegen Codeinspektion, Debug-Ausgabe oder „sollte funktionieren".
2. **Exklusiv:** Immer nur ein Agent nutzt die Hardware (Hook-Lock in `.agent/hw.lock`). Wird ein Aufruf wegen Lock abgelehnt: warten bzw. Ergebnis des anderen Agenten abwarten, nicht umgehen.
3. **Rückverfolgbar:** Jede Messung nennt Git-Hash, SHA-256 der Firmware, Requirement-ID, Messkonfiguration und Rohdatenpfad.
4. **Freilaufend messen:** Zeitmessungen nie mit aktiven Breakpoints oder angehaltenem Kern. Nach dem Debuggen: Breakpoints löschen, Reset, frei laufen lassen, dann messen.
5. **Sicherheit:** Schreibverbot für Option Bytes/OTP (STM32G474) und UTEST/DCF (SPC584B) – der Hook verweigert solche Aufrufe und prüft jedes Flash-Image vor dem Programmieren. Mass-Erase/Spannung nur nach Rückfrage (CLAUDE.md §4).

## Ablauf pro HIL-Sitzung
### 1 Vorbereitung
- Toolliste beider MCP-Server einmal ansehen und die tatsächlichen Tool-Namen für Flash, Reset, Speicher lesen, Capture, Decoder notieren (in `board-knowledge/references/learned.md`, falls dort noch nicht beschrieben).
- Firmware-Artefakt bestimmen (`commands.elf`), `git rev-parse --short HEAD` und `sha256sum <elf>` festhalten. Uncommittete Änderungen → im Report als „dirty" markieren.

### 2 Setup-Validierung (einmal pro Sitzung, vor der ersten echten Messung)
- Bekanntes Referenzsignal messen (z. B. Heartbeat-/Testpunkt-Pin aus `board-knowledge`, MCO-Ausgang oder eine Test-Firmware, die einen Pin mit bekannter Frequenz toggelt).
- Prüfen: richtiger Kanal aktiv, Pegelschwelle passend zur I/O-Spannung, plausible Frequenz.
- Schlägt das fehl, liegt das Problem vermutlich im Messaufbau, nicht in der Firmware → nicht am Code ändern, sondern E-HW (Kanal, Masse, Schwelle, Verdrahtung beschreiben).

### 3 Messspezifikation ableiten (aus `hil-spec.md` bzw. dem Akzeptanzkriterium)
- **Signale/Kanäle** laut Kanalbelegung; zusätzliche Kanäle, die die Diagnose erleichtern (Reset, Testpunkte), mitnehmen.
- **Abtastrate** `fs`: ≥ 10 × höchste relevante Signalfrequenz **und** Zeitauflösung `1/fs` ≤ Toleranz/5. Für UART ≥ 8–10 × Baudrate. Nicht über `logic_analyzer.max_sample_rate_hz` (Kanalzahl kann die maximale Rate senken).
- **Messdauer**: genug für ≥ 20 Perioden bzw. ≥ 10 Ereignisse plus Einschwingzeit nach Reset; Speichertiefe beachten.
- **Trigger**: Flanke des interessierenden Signals oder Reset-Freigabe; Pre-Trigger 10–20 %.
- **Decoder** mit expliziten Parametern (Baudrate, Bitanzahl, Parität, Stoppbits; SPI-Mode, Bitreihenfolge, CS-Polarität; I2C-Adressbreite).

### 4 Flashen und Starten
- Debug-Server (`mcp__debug-stm32__*` bzw. `mcp__debug-spc58__*`): `connect` → `flash(image)` (prüft und verifiziert, meldet SHA-256) → `reset(mode="run")` (meldet überprüften Zustand). Antworten mit `"ok": false` sind Fehlschläge, auch wenn der Aufruf selbst gelang.
- Firmware-Ausgaben über `serial_expect(pattern, timeout_s)` statt blind zu warten.
- Flashen mit Verify (Readback/CRC, falls das Tool es anbietet), danach Reset und Startzeit laut Requirement abwarten.
- Flash-Fehler: einmal mit Connect-under-Reset/geringerer SWD-Frequenz wiederholen (falls vom Tool unterstützt), sonst E-TOOL/E-HW.

### 5 Messen und auswerten
- Capture starten, ggf. Stimulus auslösen (Stimulus-Pin, zweiter MCU-Pin, Musterausgabe des LA – oder als physische Handlung beim Nutzer anfordern: E-HW).
- Kennwerte berechnen: min/max/Mittel/Standardabweichung von Periode, Pulsbreite, Duty, Latenz; dekodierte Bytes mit Zeitstempeln.
- **Bewertung mit Messunsicherheit** `u = 1/fs` (bei Flankenabständen ± 1 Abtastwert pro Flanke):
  - PASS: gesamtes Intervall [Messwert − u, Messwert + u] liegt in der Toleranz – für **alle** ausgewerteten Ereignisse, nicht nur den Mittelwert.
  - FAIL: Messwert ± u liegt vollständig außerhalb.
  - INCONCLUSIVE: Grenzfall oder `u` zu groß → Abtastrate erhöhen oder Messung anpassen; bleibt es unklar, E-HW/E-REQ.
- Plausibilität: Ergebnis gegen Erwartung aus dem Code prüfen. Ein „perfekter" Wert bei zu kleiner Ereigniszahl ist kein PASS.

### 6 Evidenz ablegen
- Report pro Requirement und Lauf: `docs/verification/<task-id>/hil/<REQ-ID>_run<n>.md` nach `assets/HIL-REPORT.template.md`. Die Zeilen `Requirement:` und `Verdict:` exakt so lassen (werden von `trace_check.py` gelesen).
- Rohdaten (Capture-Export, CSV der dekodierten Daten) nach `docs/verification/<task-id>/captures/` – große Dateien nicht in den Kontext laden, nur Kennwerte.

### 7 Bei FAIL: Diagnose mit dem Debugger
- Zuerst einordnen: Signal gar nicht vorhanden → Initialisierung, Clock, Pin-Muxing, Kern läuft nicht (HardFault?). Signal vorhanden, Timing falsch → Clock-Konfiguration, Prescaler, Tick-Basis, Rundung. Protokoll falsch → Mode, Bitreihenfolge, Adressierung, Pegel.
- Debugger: `fault_report` (hält an, dekodiert Cortex-M-Fault-Register, gestapelter PC mit Symbol), `backtrace`, `read_peripheral(<Peripherie>)` gegen die erwartete Konfiguration vergleichen, `read_variable` für Zähler/Zustände, `run_until(<Funktion>)` für Hypothesentests; Stack-Watermark per `read_memory`.
- Testpunkte: Für ISR-/Task-Timing einen Debug-Pin am Anfang/Ende setzen/löschen (nur im Debug-Build, Makro `TP_SET(n)`/`TP_CLR(n)`), messen, danach wieder entfernen oder per Build-Flag ausschalten.
- Watchdog: Beim Anhalten im Debugger kann er auslösen – Debug-Freeze konfigurieren oder berücksichtigen.
- Jede Vermutung als Hypothese loggen (`workflow_state.py hypothesis`), ein widerlegendes Experiment wählen, erst bei Bestätigung Code ändern.

### 8 Regression
Nach jedem Fix alle HIL-Tests der Aufgabe erneut ausführen, nicht nur den fehlgeschlagenen. Jede Runde mit `workflow_state.py iter hil --req <ID> --result …` zählen.

## Wann E-HW statt Codeänderung
- Kein Signal auf irgendeinem Kanal, obwohl Setup-Validierung vorher bestanden hat und der Kern nachweislich läuft.
- Pegel passen nicht zur I/O-Spannung, Signale sporadisch, Verhalten ändert sich ohne Codeänderung.
- Externer Baustein antwortet trotz korrekter Busdaten (dekodiert) nicht: Versorgung, Adresse, Pull-ups, Spannungsdomänen prüfen lassen.
- Die Messung erfordert eine physische Handlung (Taster drücken, Sensor abziehen, Kanal umstecken).
