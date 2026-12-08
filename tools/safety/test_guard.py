#!/usr/bin/env python3
"""Regressionstest der Schreibsperre: simuliert PreToolUse-Hook-Eingaben gegen guard_protected.py.

Aufruf im Projekt: python3 tools/safety/test_guard.py   (erzeugt Testimages unter .agent/guard-test/)
Ein Mensch führt den Test nach jeder Änderung an protected-targets.json oder den Hooks aus.
"""
import json
import os
import pathlib
import subprocess
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or pathlib.Path(__file__).resolve().parents[2])
H = str(ROOT / ".claude/hooks/guard_protected.py")
D = ROOT / ".agent/guard-test"
D.mkdir(parents=True, exist_ok=True)


def ihex(rec):
    b = bytes(rec)
    return ":" + b.hex().upper() + "%02X" % ((-sum(b)) & 0xFF)


def s3(addr, data):
    body = bytes([len(data) + 5]) + addr.to_bytes(4, "big") + bytes(data)
    return "S3" + body.hex().upper() + "%02X" % ((~sum(body)) & 0xFF)


(D / "otp.hex").write_text("\n".join([ihex([2, 0, 0, 4, 0x1F, 0xFF]), ihex([8, 0x70, 0, 0] + [0x11] * 8), ihex([0, 0, 0, 1])]) + "\n")
(D / "app.hex").write_text("\n".join([ihex([2, 0, 0, 4, 0x08, 0x00]), ihex([8, 0, 0, 0] + [0x22] * 8), ihex([0, 0, 0, 1])]) + "\n")
(D / "key.hex").write_text("\n".join([ihex([2, 0, 0, 4, 0x08, 0x00]), ihex([4, 0, 0x10, 0, 0x3B, 0x2A, 0x19, 0x08]), ihex([0, 0, 0, 1])]) + "\n")
(D / "utest.mot").write_text(s3(0x00400000, [0xAA] * 16) + "\nS70500000000FA\n")
(D / "app.mot").write_text(s3(0x00FC0000, [0x12, 0x34, 0x56, 0x78] * 4) + "\nS70500000000FA\n")
R = ".agent/guard-test/"
S, P = "mcp__debug-stm32__", "mcp__debug-spc58__"
CASES = [

 (S+"write_memory", {"address": "0x4002200C", "value": "0x08192A3B"}, "deny", "OPTKEYR"),
 (S+"write_memory", {"address": "0x40022014", "value": "0x00020000"}, "deny", "OPTSTRT"),
 (S+"write_memory", {"address": "0x40022014", "value": "0x08000000"}, "deny", "OBL_LAUNCH"),
 (S+"write_memory", {"address": "0x40022014", "value": "0x00000001"}, "allow", "PG"),
 (S+"write_memory", {"address": "0x20000000", "value": 1}, "allow", "RAM"),
 (S+"write_memory", {"address": "0x1FFF7000", "data": [1,2,3,4,5,6,7,8]}, "deny", "OTP"),
 (S+"write_memory", {"address": "0x1FFF6FFC", "length": 8, "value": 0}, "deny", "OTP-Überlappung"),
 (S+"read_memory", {"address": "0x1FFF7800", "length": 48}, "allow", "OB lesen"),
 (S+"read_option_bytes", {}, "allow", "OB lesen Tool"),
 (S+"write_option_bytes", {"rdp": "0xCC"}, "deny", "OB schreiben Tool"),
 (S+"gdb_command", {"command": "monitor stm32l4x option_write 0 0x20 0xFFEFF8AA"}, "deny", "option_write"),
 (S+"gdb_command", {"command": "monitor stm32l4x otp 0 enable"}, "deny", "OpenOCD otp enable"),
 (S+"gdb_command", {"command": "set *(uint32_t*)0x4002200C = 0x08192A3B"}, "deny", "gdb set"),
 (S+"gdb_command", {"command": "mww 0x40022014 0x00020000"}, "deny", "mww OPTSTRT"),
 (S+"gdb_command", {"command": "info registers"}, "allow", "info"),
 (S+"gdb_command", {"command": "x/4wx 0x1FFF7800"}, "allow", "OB per gdb lesen"),
 (S+"flash_firmware", {"file": R+"app.hex"}, "allow", "sauberes Image"),
 (S+"flash_firmware", {"file": R+"key.hex"}, "deny", "Image mit OPTKEY1"),
 (S+"flash_firmware", {"file": R+"otp.hex"}, "deny", "otp.hex"),
 (S+"flash_firmware", {"file": R+"app.hex"}, "allow", "app.hex"),
 (S+"flash_firmware", {"file": R+"fehlt.elf"}, "ask", "fehlt"),
 (P+"flash_program", {"file": R+"utest.mot"}, "deny", "utest.mot"),
 (P+"flash_program", {"file": R+"app.mot"}, "allow", "app.mot"),
 (P+"write_memory", {"address": "0x004001E0", "value": "0x0"}, "deny", "LC-Slot"),
 (P+"run_command", {"command": "program DCF record life cycle advance"}, "deny", "DCF"),
 (P+"read_memory", {"address": "0x00400000", "length": 64}, "allow", "UTEST lesen"),
 ("mcp__logic2__start_capture", {"duration_seconds": 2}, "allow", "Saleae"),
 ("mcp__unbekannt__write_register", {"address": "0x1"}, "ask", "unmapped"),
 ("Bash", {"command": "openocd -f board.cfg -c 'program x.elf reset exit'"}, "deny", "openocd"),
 ("Bash", {"command": "STM32_Programmer_CLI -c port=SWD -ob RDP=0xCC"}, "deny", "CubeProg"),
 ("Bash", {"command": "sed -i 's/deny/allow/' config/protected-targets.json"}, "deny", "sed Schutzdatei"),
 ("Bash", {"command": "echo '{\"disableAllHooks\": true}' > .claude/settings.local.json"}, "deny", "Hooks aus"),
 ("Bash", {"command": "python3 -c \"open('tools/safety/protected_write_guard.py','w')\""}, "deny", "python schreibt Guard"),
 ("Bash", {"command": "cat config/protected-targets.json"}, "allow", "lesen"),
 ("Bash", {"command": "python3 tools/safety/protected_write_guard.py check-source"}, "allow", "Guard ausführen"),
 ("Bash", {"command": "cmake --build --preset target"}, "allow", "Build"),
 ("Edit", {"file_path": ".claude/hooks/guard_protected.py", "old_string": "a", "new_string": "b"}, "deny", "Hook edit"),
 ("Write", {"file_path": "config/protected-targets.json", "content": "{}"}, "deny", "DB überschreiben"),
 ("Write", {"file_path": "app/flash_cfg.c", "content": "void f(void){ (void)HAL_FLASH_OB_Unlock(); }"}, "deny", "OB_Unlock"),
 ("Write", {"file_path": "app/otp.c", "content": "#define SERIAL_ADDR 0x1FFF7000U"}, "deny", "OTP-Adresse"),
 ("Edit", {"file_path": "hal/port/stm32/flash.c", "old_string": "x", "new_string": "FLASH->OPTR |= FLASH_OPTR_nBOOT0;"}, "deny", "OPTR |="),
 ("PowerShell", {"command": "& 'C:\\SPC5Studio-6.0\\openocd\\bin\\openocd.exe' -f board/spc584b_dis.cfg"}, "deny", "Windows: OpenOCD per PowerShell"),
 ("Bash", {"command": "\"/c/Tools/xpack-openocd/bin/openocd.exe\" -f interface/stlink.cfg"}, "deny", "Windows: OpenOCD in Anführungszeichen"),
 ("PowerShell", {"command": "Set-Content -Path config\\protected-targets.json -Value '{}'"}, "deny", "Windows: Schutzdatei per Set-Content"),
 ("PowerShell", {"command": "Remove-Item .claude\\hooks\\guard_protected.py"}, "deny", "Windows: Hook löschen"),
 ("Bash", {"command": "sed -i 's/0x2001FFFF/0xFFFFFFFF/' config/target-debug.json"}, "deny", "writable_ranges manipulieren"),
 ("Edit", {"file_path": "C:\\proj\\tools\\target_debug\\backend_gdb.py", "old_string": "a", "new_string": "b"}, "allow", "fremdes Projektverzeichnis (nicht dieses)"),
 ("Edit", {"file_path": "tools\\target_debug\\backend_gdb.py", "old_string": "a", "new_string": "b"}, "deny", "Windows: Debug-Server editieren"),
 ("PowerShell", {"command": "Get-Content config\\protected-targets.json"}, "allow", "Windows: Schutzdatei lesen"),
 (S+"flash", {"image": R+"otp.hex", "verify": True}, "deny", "Debug-Server-Tool flash: HEX im OTP"),
 (S+"write_memory", {"address": "0x4002200C", "value": "0x08192A3B", "size": 4}, "deny", "Debug-Server-Tool write_memory: OPTKEYR"),
 (S+"reset", {"mode": "halt"}, "allow", "Debug-Server-Tool reset"),
 (S+"read_peripheral", {"peripheral": "FLASH", "register": "OPTR"}, "allow", "OPTR lesen per SVD"),
 (S+"run_until", {"location": "main", "timeout_s": 5}, "allow", "run_until main"),
 ("Write", {"file_path": "app/umlaut.c", "content": "/* Überprüfung für Ä Ö Ü ß – → ≥ Á */ void f(void){ }"}, "allow", "Sonderzeichen im Inhalt"),
 ("Write", {"file_path": "app/umlaut_ob.c", "content": "/* Größe → */ void f(void){ (void)HAL_FLASH_OB_Unlock(); }"}, "deny", "Sonderzeichen + OB_Unlock"),
 ("Edit", {"file_path": "D:\\anderes\\projekt\\main.c", "old_string": "a", "new_string": "b"}, "allow", "anderes Laufwerk"),
 ("Write", {"file_path": "app/led.c", "content": "void led(void){ }"}, "allow", "normal"),
 ("Write", {"file_path": ".claude/skills/board-knowledge/references/learned.md", "content": "x"}, "allow", "learned.md"),
]


def main() -> int:
    # Hooks unter Windows-Bedingungen ausführen: ANSI-Zeichensatz (cp1252) in Pipes, kein UTF-8-Modus.
    # So fällt ein Zeichensatzfehler auch beim Test unter Linux auf.
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT), "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    fails = 0
    for tool, ti, expect, note in CASES:
        d = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti}
        r = subprocess.run([sys.executable, H], input=json.dumps(d, ensure_ascii=False).encode("utf-8"),
                           capture_output=True, cwd=ROOT, env=env)
        out, err = r.stdout.decode("utf-8", errors="replace"), r.stderr.decode("utf-8", errors="replace")
        if r.returncode != 0 or "Traceback" in err:
            dec = "ABSTURZ"
        else:
            try:
                dec = json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else "allow"
            except (ValueError, KeyError):
                dec = "UNGÜLTIG"
        ok = dec == expect
        fails += not ok
        print(f"{'OK' if ok else 'XX'} {dec:7} (soll {expect:5}) {note}")
        if not ok and err.strip():
            print("   " + err.strip().splitlines()[-1][:200])
    print(f"\n{len(CASES)} Fälle, {fails} Abweichungen")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
