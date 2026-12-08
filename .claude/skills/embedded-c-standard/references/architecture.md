# Architektur-Referenz

## Inhalt
1. Schichten und erlaubte Abhängigkeiten
2. HAL-Schnittstellen und Testbarkeit
3. ISR-Muster
4. Nebenläufigkeitsmodell
5. Zustandsautomaten
6. Zeit- und Ressourcenbudget
7. Initialisierung, Fehler, sicherer Zustand
8. Teststrategie und Werkzeuge
9. Compiler-Optionen
10. Architekturdokumentation

## 1 Schichten und erlaubte Abhängigkeiten
| Schicht | Verantwortung | darf einbinden | Host-testbar |
|---|---|---|---|
| app | Anwendungsfälle, Betriebsmodi, Zustandsautomaten | services, drivers, hal | ja |
| services | Protokolle (Framing, CRC), Scheduler, Logging, Filter, Ringpuffer | services, hal | ja |
| drivers | externe Bausteine (Sensor, Display, EEPROM) | hal | ja (mit HAL-Fakes) |
| hal | Schnittstellen (`hal_gpio.h`, `hal_i2c.h`, `hal_timer.h`, …) | `<stdint.h>`, `<stdbool.h>` | – |
| hal/port/<mcu> | Implementierung der HAL mit Vendor-SDK/Registern | hal, Vendor, CMSIS | nein → HIL |
| bsp | Pins, Clock-Tree, Startup, Linkerskript, Init-Reihenfolge | alle | nein → HIL |

Erlaubt: Aufrufe nach unten und Callbacks nach oben (Registrierung beim `init`). Verboten: Includes nach oben, Vendor-Header außerhalb port/bsp, Zugriff auf `static`-Daten fremder Module.

## 2 HAL-Schnittstellen und Testbarkeit
- **Standard: Link-Seams.** `hal_gpio.h` deklariert Funktionen; das Target linkt `hal/port/<mcu>/hal_gpio.c`, der Host-Test linkt `tests/fakes/fake_hal_gpio.c` (oder CMock-generierte Mocks). Kein Laufzeit-Overhead, einfach zu lesen.
- **Funktionszeiger-Interface** nur, wenn zur Laufzeit mehrere Implementierungen existieren (z. B. zwei Sensortypen):
```c
typedef struct {
    temp_status_t (*read_mdeg)(int32_t *out_mdeg);
} temp_sensor_if_t;
```
- HAL-Schnittstellen sind **anwendungsnah und minimal** (`hal_gpio_write(HAL_PIN_LED_STATUS, true)`), nicht ein Abbild aller Registerbits.
- Pin-Bezeichner als Enum in `bsp/board_pins.h` (logische Namen), die Zuordnung zu Port/Pin nur in `bsp/`.

## 3 ISR-Muster
```c
/* hal/port/<mcu>/hal_uart.c */
static volatile uint16_t s_rx_head;                 /* nur ISR schreibt */
static uint8_t s_rx_buf[HAL_UART_RX_BUF_BYTES];     /* Größe = Zweierpotenz */

void USART2_IRQHandler(void)
{
    if ((USART2->ISR & USART_ISR_RXNE) != 0U)
    {
        const uint8_t byte = (uint8_t)(USART2->RDR & 0xFFU);   /* Lesen quittiert das Flag */
        s_rx_buf[s_rx_head & (HAL_UART_RX_BUF_BYTES - 1U)] = byte;
        s_rx_head++;
    }
    else
    {
        /* Fehlerflags quittieren und zählen, nie still ignorieren */
    }
}
```
Verbraucher liest im Hauptkontext mit eigenem `tail`-Index; ein Produzent und ein Konsument, Indizes ≤ Wortbreite → ohne Sperre korrekt. Überlauf erkennen und als Fehler zählen.

## 4 Nebenläufigkeitsmodell (im ADR festlegen)
| Modell | geeignet für | Regeln |
|---|---|---|
| Superloop + Interrupts | kleine Systeme, wenige Zeitebenen | Hauptschleife ruft Module zyklisch auf; jede Funktion kehrt in begrenzter Zeit zurück; Zeitbasis aus Hardware-Tick |
| Ereignisgesteuert (Run-to-Completion, Event-Queue) | reaktive Systeme | Events mit fester Queue-Länge, Überlauf = Fehler |
| RTOS | mehrere Zeitebenen, blockierende Kommunikation | Tasks pro Zeitebene, statische Allokation der RTOS-Objekte, Prioritäten nach Rate-Monotonic, Mutex mit Prioritätsvererbung, Stack-Watermark überwachen |

## 5 Zustandsautomaten
- Zustände als Enum, Ereignisse als Enum, Übergänge in einer Funktion pro Zustand oder in einer Tabelle.
- Jeder Zustand behandelt jedes Ereignis explizit (auch „ignorieren" ist eine Entscheidung) → `default` führt in den Fehlerzustand.
- Übergänge als Diagramm (Mermaid `stateDiagram-v2`) in `ARCHITECTURE.md`; jeder Übergang hat einen Unit-Test.

## 6 Zeit- und Ressourcenbudget
- **Zeit**: Tabelle pro periodischer Funktion/ISR mit Periode, WCET-Schätzung, Deadline. Messung auf dem Target über Testpunkt-Pin + Logic Analyzer (siehe `hil-verification`).
- **Flash/RAM**: Grenzen in `config/agent-config.json` (`gates.flash_budget_bytes`, `gates.ram_budget_bytes`); Gate „memory_budget" vergleicht mit `size`.
- **Stack**: `-fstack-usage` liefert pro Funktion den Bedarf; schlimmster Aufrufpfad (+ verschachtelte ISRs) ≤ 75 % des reservierten Stacks. Auf dem Target zusätzlich Stack-Painting und Watermark per Debugger lesen.
- **CPU-Last**: Idle-Zähler oder Testpunkt; Ziel ≤ 70 % im ungünstigsten Betriebsfall.

## 7 Initialisierung, Fehler, sicherer Zustand
1. Startup → Clock (bsp) → GPIO in sicheren Zustand (bsp) → HAL-Ports → Treiber → Services → App → Interrupts freigeben → Watchdog starten.
2. Jeder `init` liefert Status; ein Fehler führt in einen dokumentierten Degradations- oder Fehlerzustand, nie in undefiniertes Weiterlaufen.
3. Fault-Handler: Fault-Status- und Adressregister sowie gestapelten PC/LR in `.noinit` sichern, sicheren Zustand herstellen, Reset. Beim nächsten Start auswerten und melden.

## 8 Teststrategie und Werkzeuge
| Ebene | Wo | Werkzeug | Orakel |
|---|---|---|---|
| Unit | Host | Unity + CMock (C) oder GoogleTest + FFF | Assertions, ASan/UBSan |
| Integration (Software) | Host | dieselben, mehrere echte Module + HAL-Fakes | Assertions |
| Integration (Hardware) / System | Target | Debugger-MCP + Logic-Analyzer-MCP | Messung gegen Akzeptanzkriterium |
- Host-Tests mit `-fsanitize=address,undefined -fno-sanitize-recover` und `--coverage`; Coverage mit gcovr, für geänderte Zeilen mit diff-cover.
- Zeitabhängige Logik über eine fakebare Zeitquelle (`hal_tick_get_ms()`) testen, nie über echtes Warten.
- Testfallentwurf: Äquivalenzklassen, Grenzwerte (min, min−1, max, max+1), jeder Fehlerpfad, jeder Zustandsübergang.

## 9 Compiler-Optionen (GCC, Target und Host)
`-std=c11 -Wall -Wextra -Wpedantic -Werror -Wconversion -Wsign-conversion -Wshadow -Wdouble-promotion -Wformat=2 -Wundef -Wcast-align -Wcast-qual -Wstrict-prototypes -Wmissing-prototypes -Wswitch-default -Wswitch-enum -Wnull-dereference -Wlogical-op -Wduplicated-cond -Wjump-misses-init -fno-common -fstack-usage`
Target zusätzlich: `-ffunction-sections -fdata-sections -Wl,--gc-sections -Wl,-Map=firmware.map`. Vendor-Code in `third_party/` mit `SYSTEM`-Includes, damit dessen Warnungen nicht das Gate brechen.

## 10 Architekturdokumentation
- `docs/architecture/ARCHITECTURE.md` (Vorlage `assets/ARCHITECTURE.template.md`): Kontext, Schichtenbild, Modulliste mit Verantwortung, Schnittstellen, Nebenläufigkeit und Prioritäten, Zeit-/Ressourcenbudget, Fehlerkonzept.
- ADRs in `docs/architecture/adr/ADR-nnnn-<titel>.md` (Vorlage `assets/ADR.template.md`): eine Entscheidung pro Datei, Status, Kontext, Optionen, Entscheidung, Konsequenzen.
- Bestehende Projekte: `docs/architecture/AS-IS.md` (Skill `legacy-onboarding`) beschreibt den Ist-Zustand und die Abbildung auf die Schichten.
