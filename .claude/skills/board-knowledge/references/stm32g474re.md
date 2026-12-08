# STM32G474RE auf NUCLEO-G474RE

## Steckbrief
- MCU: STM32G474RE, Cortex-M4F, bis 170 MHz, 512 KB Flash (Single-/Dual-Bank über Option-Bit DBANK), 128 KB SRAM inkl. CCM-SRAM, little endian. Referenzhandbuch: RM0440. [PRÜFEN: Revision eintragen]
- Board: NUCLEO-G474RE mit integriertem ST-LINK (SWD). Board-Handbuch: [PRÜFEN: UM-Nummer]
- I/O-Spannung: 3,3 V → Saleae-Schwelle entsprechend.

## Pinbelegung und Saleae-Kanäle
| Signal | Pin | Richtung | aktiv | Saleae-Kanal | Quelle/Status |
|---|---|---|---|---|---|
| LED_STATUS (LD2) | PA5 | out | high | CH0 | [PRÜFEN] |
| BTN_USER (B1) | PC13 | in | [PRÜFEN] | CH1 | [PRÜFEN] |
| VCP_TX / VCP_RX | PA2 / PA3 (LPUART1?) | out/in | – | CH2 / CH3 | [PRÜFEN: LPUART1 oder USART2] |
| TP_DEBUG0 | <Pin> | out | high | CH7 | Testpunkt, nur Debug-Build |
- Stimulus für Taster/Entprellung: <freier Pin gebrückt auf PC13> [PRÜFEN/ergänzen]

## Clock
- HSE: [PRÜFEN: Quarz auf dem Board vorhanden? Frequenz?] · SYSCLK-Ziel: <…> · Tick: SysTick 1 ms

## Schutzmechanismen (gesperrt, siehe protected-targets.json)
- **Irreversibel:** RDP Level 2 (Option Bytes und Debug danach dauerhaft gesperrt); OTP 0x1FFF7000–0x1FFF73FF (1 KB, jede Stelle nur einmal programmierbar); PCROP wird mit RDP 2 dauerhaft. Quelle: RM0440, AN4758.
- **Produktionsrelevant, reversibel:** RDP Level 1 (Rückkehr zu Level 0 löscht den Flash), WRP, nBOOT0/nSWBOOT0, BOR_LEV, IWDG_SW, DBANK, BOOT_LOCK/SEC_SIZE (Securable Memory Area).
- Einziger Weg zu all dem: `FLASH_OPTKEYR` (OPTKEY1/OPTKEY2) + `OPTSTRT` + `OBL_LAUNCH` → gesperrt. Normales Programmieren (FLASH_KEYR, PG/PER/STRT) bleibt erlaubt.
- Option Bytes **lesen** ist erlaubt (z. B. RDP-Level prüfen).

## Debug- und Flash-Besonderheiten
- PA13/PA14 (SWDIO/SWCLK) nie umkonfigurieren – sonst nur noch Connect-under-Reset. [PRÜFEN]
- Low-Power-Modi: Debug in Stop/Standby über DBGMCU erhalten, sonst bricht die Verbindung ab. [PRÜFEN: Registerbits]
- Watchdog beim Anhalten: IWDG/WWDG im Debug über DBGMCU einfrieren. [PRÜFEN: Registerbits]
- Debug-Server `debug-stm32` (OpenOCD + arm-none-eabi-gdb, Ports 3333/6666); SVD-Peripherienamen wie im Referenzhandbuch (z. B. `GPIOA`, `RCC`, `FLASH`).

## Errata
- <ES-Nummer, relevantes Erratum, Workaround> [ergänzen]
