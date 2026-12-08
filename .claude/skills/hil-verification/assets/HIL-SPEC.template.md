# HIL-Testspezifikation – <task-id>

| Feld | Wert |
|---|---|
| Firmware | `build/target/firmware.elf` (Debug-/Release-Build: …) |
| Kanalbelegung | siehe Skill `board-knowledge` |

## HIL-<n>: <Kurztitel>
- **Requirement:** SYS-001
- **Vorbedingung:** Reset, 1 s Einschwingzeit; keine physische Handlung nötig | physische Handlung: <…>
- **Signale:** CH0 = LED_STATUS
- **Abtastrate / Dauer / Trigger:** 1 MHz / 12 s / steigende Flanke CH0, 10 % Pre-Trigger
- **Decoder:** – | UART 115200 8N1 auf CH1 | …
- **Auswertung:** Periode und Duty über alle vollständigen Perioden
- **Akzeptanz:** Periode 500 ms ± 1 % (495–505 ms), Duty 50 % ± 2 %; alle Perioden, nicht nur Mittelwert
- **Messunsicherheit:** 1 µs (1/fs) – deutlich kleiner als Toleranz 5 ms ✔
