# target-debug – MCP-Server zum Flashen, Resetten und Debuggen (Windows)

Ein Server für beide Controller, pro Target einmal registriert. Backends: **OpenOCD + GDB/MI** (Standard für beide)
oder ein **externer GDB-Server** (z. B. ST-LINK_gdbserver) oder **PLS UDE per COM** (experimentell, nur SPC584B).

## Werkzeuge (für beide Targets gleich)
| Werkzeug | Zweck | Rückmeldung |
|---|---|---|
| `connect`, `disconnect`, `status` | Sitzung starten/beenden, Zustand | Zielzustand über OpenOCD-Tcl (`halted`/`running`), Frame |
| `flash(image, verify)` | ELF/HEX/S-Record programmieren | SHA-256, `verified`, Frame nach Reset-Halt; Image vorher gegen Schreibsperre geprüft |
| `reset(mode=halt\|run)` | Reset | überprüfter Zustand, Reset-Frame |
| `halt`, `resume`, `step(line\|over\|instruction\|out)` | Ausführung | Frame bzw. `verified: running` |
| `set_breakpoint`, `list_breakpoints`, `delete_breakpoints` | Hardware-Breakpoints | Adresse, Funktion, Zeile, Treffer |
| `run_until(location, timeout_s)` | bis Breakpoint/Timeout laufen | Stopgrund, Frame, Backtrace; bei Timeout angehalten |
| `backtrace`, `read_registers`, `read_variable` | Inspektion | nur lesende Ausdrücke (keine Zuweisungen/Aufrufe) |
| `read_memory(address, length)` | Speicher lesen | Hex + 32-Bit-Wörter; läuft das Ziel, über OpenOCD ohne Anhalten (Cortex-M) |
| `write_memory(address, value, size)` | Speicher schreiben | nur `writable_ranges` + Schreibsperre; Rücklese-Prüfung |
| `read_peripheral(peripheral, register)` | Register per SVD-Name, in Bitfelder zerlegt | Register mit Lese-Seiteneffekt werden übersprungen |
| `fault_report` | Fehleranalyse | Cortex-M: CFSR/HFSR/MMFAR/BFAR dekodiert, gestapelter Rahmen, Symbol |
| `serial_read`, `serial_expect`, `serial_write` | virtueller COM-Port des Boards | Text, Treffer, Zeit bis zum Treffer |

Bewusst **nicht** vorhanden: freie Debugger-/Monitor-Befehle, Option Bytes, OTP, UTEST/DCF, Mass-Erase, Spannung.

## 1 Grundlagen (einmalig)
1. **Python ≥ 3.11** von python.org mit „Add to PATH". Die Kit-Skripte rufen `python3` auf: im Python-Installationsordner
   `copy python.exe python3.exe` und unter *Einstellungen › Apps › Erweiterte App-Einstellungen › App-Ausführungsaliase*
   die Einträge für `python`/`python3` ausschalten – nur falls `python3 --version` den Microsoft Store öffnet statt eine Version auszugeben.
2. **Git for Windows** (Git Bash) – für das Bash-Werkzeug von Claude Code und `quality_gates.sh`.
3. `python3 -m pip install -r tools/target_debug/requirements.txt`
4. Claude Code ≥ v2.1.295.

## 2 STM32G474RE (NUCLEO-G474RE, ST-LINK)
1. ST-LINK-USB-Treiber installieren (kommt mit STM32CubeProgrammer/CubeIDE) und die ST-LINK-Firmware aktualisieren.
2. OpenOCD für Windows (z. B. xPack OpenOCD) und die Arm GNU Toolchain (`arm-none-eabi-gdb.exe`) installieren, Pfade in
   `config/target-debug.json` eintragen. Im `openocd/scripts`-Ordner prüfen, dass `interface/stlink.cfg` und
   `target/stm32g4x.cfg` existieren. [PRÜFEN]
3. SVD-Datei für STM32G474 (ST-Website bzw. STM32CubeIDE-Installation) eintragen.
4. Manuell testen (zwei PowerShell-Fenster):
   ```powershell
   openocd.exe -f interface/stlink.cfg -f target/stm32g4x.cfg      # erwartet: "Listening on port 3333 for gdb connections"
   arm-none-eabi-gdb.exe build/target/firmware.elf -ex "target extended-remote :3333" -ex "monitor reset halt" -ex "info registers pc"
   ```
5. Alternative ohne OpenOCD: `ST-LINK_gdbserver` aus STM32CubeCLT starten und in der Konfiguration
   `"openocd": null`, `"gdb_remote": "localhost:<port>"`, `"flash_method": "gdb-load"` setzen.

## 3 SPC584B (SPC584B-DIS, eingebauter PLS-Debugger)
**Weg A – OpenOCD (empfohlen, lizenzfrei):** SPC5Studio bzw. AutoDevKit Studio installieren; sie enthalten das OpenOCD von ST
mit SPC58-Board-Konfigurationen, SPC58-SVD-Dateien und einen PowerPC-VLE-GDB. Pfade in `config/target-debug.json` eintragen
und prüfen, ob `openocd/scripts/board/` eine Datei für das SPC584B-DIS enthält. [PRÜFEN]
```powershell
openocd.exe -s C:/SPC5Studio-6.0/openocd/scripts -f board/spc584b_dis.cfg -c "gdb_port 3334"
<ppc-vle-gdb>.exe build/target/firmware.elf -ex "set architecture powerpc:vle" -ex "set remotetimeout 200" -ex "target extended-remote :3334" -ex "monitor gdb_breakpoint_override hard" -ex "info registers pc"
```
Meldet OpenOCD JTAG-Scan-/IDCODE-Fehler, liegt es meist am USB-Treiber des eingebauten Debuggers. Vor einem Treiberwechsel
(z. B. mit Zadig) bedenken, dass danach PLS UDE ggf. nicht mehr auf den Debugger zugreifen kann. [PRÜFEN]

**Weg B – PLS UDE (experimentell):** UDE installieren, Workspace für das Board anlegen, in der Konfiguration
`"backend": "ude"` und unter `ude` ProgID/Workspace-Zugriff laut UDE-Hilfe („Object Model") eintragen.
Umgesetzt sind nur dokumentierte Funktionen (Laden, Go/Break/Step, Reset, Speicher/Register/Variablen lesen);
Breakpoints, `run_until`, SVD und `fault_report` melden „nicht umgesetzt".

`writable_ranges` für SPC584B erst nach Prüfung der SRAM-Adressen in RM0449 füllen – leer heißt: `write_memory` gesperrt.

## 4 Beim Claude Code registrieren (im Projektordner, absolute Pfade)
```powershell
claude mcp add -s project debug-stm32 -- python3 -X utf8 C:/work/fw/tools/target_debug/target_debug_mcp.py --target stm32g474re --project C:/work/fw
claude mcp add -s project debug-spc58 -- python3 -X utf8 C:/work/fw/tools/target_debug/target_debug_mcp.py --target spc584b --project C:/work/fw
claude mcp add -s project --transport http logic2 http://127.0.0.1:10530
```
Die Servernamen müssen zu `config/protected-targets.json → mcp_servers` und zu `.claude/agents/hil-verifier.md` passen.
Beide Targets nutzen eigene Ports (3333/6666 bzw. 3334/6667) und können gleichzeitig verbunden sein.

## 5 Prüfen
```powershell
python3 tools/target_debug/check_setup.py                    # Werkzeuge, Pfade, Pakete, COM-Ports, Schreibsperre-Tests
python3 tools/target_debug/check_setup.py --smoke stm32g474re   # mit Hardware verbinden und Zustand lesen
python3 tools/target_debug/check_setup.py --smoke spc584b
```

## 6 Host-Unit-Tests unter Windows
Mit dem verbreiteten MinGW-GCC stehen AddressSanitizer/UBSan nicht zur Verfügung. Empfehlung: Host-Tests und Coverage in
WSL laufen lassen, die Hardware bleibt unter Windows. Beispiel für `config/agent-config.json → commands`:
`"run_host_tests": "wsl -e bash -lc 'cd /mnt/c/work/fw && ctest --preset host-test --output-on-failure'"`.
Alternativ eine Clang-basierte Toolchain mit Sanitizer-Unterstützung verwenden.

## 7 Sicherheit
- Der Server prüft Images und Schreibzugriffe selbst mit `tools/safety/protected_write_guard.py` (fail-closed) – zusätzlich
  zu den Claude-Code-Hooks. Server, Konfiguration und Schutzmodul sind für den Agenten schreibgeschützt.
- Direkte Aufrufe von OpenOCD, GDB, CubeProgrammer oder UDE per Bash/PowerShell sind gesperrt; Hardware nur über diesen Server.
- Empfohlen: `config/`, `tools/safety/`, `tools/target_debug/` und `.claude/hooks/` per NTFS-Rechten für das Benutzerkonto,
  unter dem Claude Code läuft, auf „Lesen" setzen (oder schreibgeschützt markieren) und die Schutz-Hooks in die Managed Settings legen.
