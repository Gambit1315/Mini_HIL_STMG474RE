# SPC584B70E1 auf SPC584B-DIS

## Steckbrief
- MCU: SPC584B70E1, SPC58 4B-Line („Chorus"), e200z4, 120 MHz, 2 MB Code-Flash, HSM, Power Architecture mit VLE, **big endian**. Referenzhandbuch: RM0449. [PRÜFEN: Revision eintragen]
- Board: SPC584B-DIS (eQFP64) mit integriertem PLS-Debugger (JTAG), USB-Virtual-COM-Port, 3 User-LEDs, Taster USER und RESET, externe Versorgung möglich. Datenkurzblatt: DB3700.
- Flashen/Debuggen laut ST: PLS UDE (auch per Kommandozeile MemtoolCli) oder OpenOCD mit einer von SPC5Studio erzeugten Board-Konfiguration. Für den Agenten nur über den Debugger-MCP-Server `debug-spc58`.
- I/O-Spannung der genutzten Pins: [PRÜFEN: 3,3 V oder 5 V] → Saleae-Schwelle/Gerät entsprechend.

## Pinbelegung und Saleae-Kanäle
| Signal | Pin | Richtung | aktiv | Saleae-Kanal | Quelle/Status |
|---|---|---|---|---|---|
| LED_USER1 | <Pin> | out | [PRÜFEN] | CH0 | [PRÜFEN: Schaltplan] |
| BTN_USER | <Pin> | in | [PRÜFEN] | CH1 | [PRÜFEN] |
| VCP_TX / VCP_RX | <LINFlexD-Pins> | out/in | – | CH2 / CH3 | [PRÜFEN] |
| TP_DEBUG0 | <Pin> | out | high | CH7 | Testpunkt, nur Debug-Build |

## Clock
- Quelle: [PRÜFEN: XOSC-Frequenz auf dem Board] · Systemtakt-Ziel: <…> · Tick: <STM/PIT …>

## Schutzmechanismen (gesperrt, siehe protected-targets.json)
- **UTEST-Flash 0x00400000–0x00403FFF ist OTP.** Darin liegen DCF-Records (Device Configuration Format): Zensur, JTAG-/Debug-Passwörter, PASS-Lock-Konfiguration, Spannungsmonitor-Resets, Self-Test-Konfiguration sowie die Life-Cycle-Slots (bei ST-Bausteinen ab 0x004001E0). Einmal programmiert, nicht rücknehmbar; ein fortgeschalteter Life Cycle mit Zensur ohne bekanntes Passwort macht den Baustein für Debug/Programmierung unbrauchbar. Quellen: Lauterbach-Debugger-Handbuch MPC5xxx/SPC5xx, SMH FlashRunner-Applikationshinweis, ST TN1356/AN4557, NXP AN12092 (gleiche C55-Flash-/PASS-Architektur).
- Nie: DCF-Records schreiben, UTest-Modus des Flash-Controllers aktivieren, Life Cycle fortschalten, Zensur/Passwörter setzen.
- UTEST **lesen** (z. B. Life-Cycle-Status prüfen) ist erlaubt.

## Debug- und Flash-Besonderheiten
- Software-Watchdog (SWT) nach Reset: [PRÜFEN: standardmäßig aktiv? Startup-Code von SPC5Studio deaktiviert/bedient ihn?]
- Code-Flash-Adressbereich und Blockgrößen: [PRÜFEN: RM0449 Memory Map] – Flash-Images müssen ausschließlich dort liegen.
- Debug-Server `debug-spc58` (OpenOCD von ST + PowerPC-VLE-GDB, Ports 3334/6667, oder experimentell UDE). `fault_report` dekodiert hier nicht automatisch – Syndromregister laut RM0449 auswerten.

## Errata
- <Erratum, Workaround> [ergänzen]
