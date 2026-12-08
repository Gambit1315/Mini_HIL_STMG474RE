---
name: requirements-ears
description: Erstellt, ändert und prüft Embedded-Requirements im EARS-Format (Easy Approach to Requirements Syntax) mit IDs, Verfeinerung SYS→SWE, Verifikationsmethode und messbaren Akzeptanzkriterien (Einheit, Toleranz, Logic-Analyzer-Kanal). Verwende ihn immer, wenn aus einer Zielbeschreibung Anforderungen entstehen, bestehende Anforderungen geändert werden oder Akzeptanzkriterien/Testbarkeit geklärt werden müssen – auch wenn der Nutzer nur ein grobes Ziel nennt (requirements, Anforderungen, Lastenheft, Pflichtenheft, acceptance criteria).
---

# Requirements im EARS-Format

## Ablauf
1. Ziel des Nutzers in 1–3 Sätzen paraphrasieren (`STK-n`, Stakeholder-Ziel).
2. **SYS-Requirements** ableiten: von außen beobachtbares Verhalten an Pins, Bussen, Schnittstellen → meist T-HIL (Logic Analyzer).
3. **SWE-Requirements** ableiten: Verhalten einzelner Module → T-UNIT (Host). Jede SWE nennt mit `Refines:` ihre SYS.
4. Für jede beteiligte Schnittstelle die Checkliste „Vergessene Aspekte" durchgehen. Fehlendes als `Q-n` (Frage) oder `ASSUMPTION-n` (Annahme mit vorgeschlagenem Default).
5. Jede Anforderung gegen die Qualitätskriterien prüfen.
6. In `docs/requirements/REQUIREMENTS.md` eintragen (Vorlage `assets/REQUIREMENTS.template.md`), Status `draft`. IDs nie wiederverwenden.
7. Gate G1 (siehe `embedded-workflow`). Nach Freigabe Status `approved`.

## EARS-Muster
Schlüsselwörter englisch; Satzrest projektweit einheitlich Englisch oder Deutsch.
| Muster | Schablone |
|---|---|
| Ubiquitous | The <system> shall <response>. |
| Event-driven | When <trigger>, the <system> shall <response>. |
| State-driven | While <state>, the <system> shall <response>. |
| Unwanted behaviour | If <unwanted condition>, then the <system> shall <response>. |
| Optional feature | Where <feature is included>, the <system> shall <response>. |
| Complex | While <state>, when <trigger>, the <system> shall <response>. |

Beispiele:
- SYS-010 (Event): When BTN_USER is held low for at least 50 ms, the firmware shall toggle LED_STATUS within 10 ms.
- SYS-011 (Unwanted): If the temperature sensor does not acknowledge its I2C address within 2 ms, then the firmware shall retry at most 3 times and then drive LED_ERROR high.
- SWE-020 (Refines SYS-010): When the debounce module receives 5 consecutive identical samples at a 10 ms sample period, it shall report the new button state.

## Pflichtfelder
ID · EARS-Satz · Begründung · `Verification:` (T-UNIT | T-INT | T-HIL | A = Analyse | I = Inspektion) · `Acceptance:` Messgröße, Sollwert, Toleranz, Messbedingung · `Refines:` · `Priority:` must/should · `Status:` draft/approved/changed.

## Qualitätskriterien (angelehnt an ISO/IEC/IEEE 29148)
- Atomar: genau ein „shall".
- Eindeutig: keine Wörter wie „schnell", „ungefähr", „möglichst", „robust", „etc.", „und/oder".
- Verifizierbar: Zahl + Einheit + Toleranz. Die Toleranz muss deutlich größer sein als die Messunsicherheit (≈ 1/Abtastrate, siehe `hil-verification`).
- Lösungsneutral, außer bei echten Constraints (vorgegebener Pin, Peripherie, Protokoll).
- Konsistent mit bestehenden Requirements. Konflikt oder stille Änderung eines approved Requirements → E-REQ.
- Vollständig: zu jedem Event-/State-Requirement mindestens ein Unwanted-Behaviour-Requirement (Timeout, ungültige Eingabe, Busfehler, Überlauf, Spannungseinbruch).

## Checkliste „Vergessene Aspekte" (Embedded)
- **Zeit**: Periode, Latenz, Jitter, Timeout, Startzeit nach Reset, Entprellung, Abtastrate.
- **Zustände**: Verhalten nach Power-On und Reset, sicherer Zustand der Ausgänge, Low-Power, Fehlerzustand und Recovery.
- **Schnittstellen**: Baudrate/Takt, Datenformat, Endianness, CPOL/CPHA, Adressen, Pull-ups, Spannungspegel, CS-Timing, Wiederholversuche.
- **Ressourcen**: Flash/RAM/Stack-Budget, CPU-Last, Interrupt-Prioritäten, DMA-Kanäle.
- **Robustheit**: Watchdog, Brown-out, Fault-Handler, Pufferüberlauf, Wertebereiche, Skalierung und Einheiten.
- **Diagnose**: Fehlercodes, Logging, Testpunkte (Debug-Pins) für die Messbarkeit.
- **Nebenläufigkeit**: gemeinsame Daten ISR↔Hauptkontext/Task, Reentrancy.

## Messbarkeit mit dem Logic Analyzer
Akzeptanzkriterien so formulieren, dass Signal, Kanal und Auswertung direkt ablesbar sind:
`Acceptance: LED_STATUS (LA CH0): Periode 500 ms ± 1 %, Duty 50 % ± 2 %, über ≥ 20 Perioden, 1 s nach Reset.`
Muss ein internes Ereignis gemessen werden (ISR-Laufzeit, Task-Start), einen Testpunkt als abgeleitete Anforderung aufnehmen (`SWE-…`, Priority should, nur Debug-Build, Pin aus `board-knowledge`).

## Änderungen an approved Requirements
Nie stillschweigend. Neue Fassung mit Status `changed`, alte Formulierung unter „History" mit Datum und Grund. Immer Teil von G1 oder einer E-REQ-Eskalation.
