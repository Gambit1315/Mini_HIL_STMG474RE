# Requirements – <Projektname>

> Format wird von `tools/trace/trace_check.py` geparst: Überschrift `### <ID>: <Titel>`,
> darunter Felder als Listenpunkte `- **Feld:** Wert`. IDs: `SYS-nnn`, `SWE-nnn`.

## Stakeholder-Ziele
- **STK-1:** <Ziel des Nutzers in eigenen Worten>

## Annahmen und offene Fragen
| ID | Inhalt | Vorschlag/Default | Status |
|---|---|---|---|
| ASSUMPTION-1 | LED_STATUS ist active-high an PA5 | – | offen |
| Q-1 | Soll die Blinkfrequenz zur Laufzeit änderbar sein? | nein | offen |

## Systemanforderungen (SYS)

### SYS-001: Status-LED blinkt im Normalbetrieb
- **Text:** While the firmware is in state RUN, the firmware shall toggle LED_STATUS with a period of 500 ms.
- **Rationale:** Sichtbare Lebendanzeige.
- **Verification:** T-HIL
- **Acceptance:** LED_STATUS (LA CH0): Periode 500 ms ± 1 %, Duty 50 % ± 2 %, gemessen über ≥ 20 Perioden ab 1 s nach Reset.
- **Priority:** must
- **Status:** draft

### SYS-002: Fehleranzeige bei Sensorausfall
- **Text:** If the temperature sensor does not acknowledge within 2 ms, then the firmware shall retry at most 3 times and then drive LED_ERROR high.
- **Verification:** T-HIL
- **Acceptance:** Sensor abgezogen (manuelle Vorbereitung): I2C-Decode (LA CH2/CH3) zeigt genau 4 Adressversuche mit NACK, danach LED_ERROR (LA CH1) high innerhalb 10 ms.
- **Priority:** must
- **Status:** draft

## Softwareanforderungen (SWE)

### SWE-001: Blink-Zeitbasis
- **Text:** When the 1 ms system tick has occurred 250 times since the last toggle, the led_ctrl module shall toggle the LED output.
- **Refines:** SYS-001
- **Verification:** T-UNIT
- **Acceptance:** Unit-Test mit Fake-Tick: Toggle exakt beim 250. Tick, nicht beim 249.
- **Priority:** must
- **Status:** draft

## History
| Datum | ID | Änderung | Grund |
|---|---|---|---|
