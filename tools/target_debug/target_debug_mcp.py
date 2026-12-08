#!/usr/bin/env python3
"""target-debug: MCP-Server zum Flashen, Resetten und Debuggen von STM32G474RE und SPC584B.

Ein Server, pro Target einmal registriert (Name = Schlüssel in config/protected-targets.json → mcp_servers):
  claude mcp add debug-stm32 -- python3 -X utf8 <projekt>/tools/target_debug/target_debug_mcp.py --target stm32g474re
  claude mcp add debug-spc58 -- python3 -X utf8 <projekt>/tools/target_debug/target_debug_mcp.py --target spc584b

Grundsätze: feste, typisierte Werkzeuge statt freier Debugger-Befehle; jede Aktion meldet einen überprüften
Zustand zurück; Schreibsperre für gesperrte Register/Bereiche zusätzlich im Server (fail-closed);
keine Werkzeuge für Option Bytes, OTP, UTEST, Mass-Erase oder Spannungseinstellungen.
"""
import argparse
import json
import os
import pathlib
import sys
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from backend_gdb import GdbBackend, ToolError  # noqa: E402
from mi import MiError  # noqa: E402
from support import Guard, SerialPort  # noqa: E402

try:  # MCP-Python-SDK 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # 1.x
    from mcp.server.fastmcp import FastMCP as _Server
try:
    from mcp.types import ToolAnnotations
except ImportError:  # pragma: no cover
    ToolAnnotations = None

ap = argparse.ArgumentParser()
ap.add_argument("--target", required=True, help="stm32g474re | spc584b (Schlüssel in config/target-debug.json)")
ap.add_argument("--project", default=os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
ap.add_argument("--config", default=None, help="Standard: <project>/config/target-debug.json")
ARGS = ap.parse_args()
PROJECT = pathlib.Path(ARGS.project).resolve()
CFG_ALL = json.loads(pathlib.Path(ARGS.config or PROJECT / "config/target-debug.json").read_text(encoding="utf-8"))
CFG = CFG_ALL["targets"][ARGS.target]
GUARD = Guard(PROJECT, ARGS.target)
if CFG.get("backend") == "ude":
    from backend_ude import UdeBackend  # noqa: E402
    B = UdeBackend(CFG, ARGS.target, PROJECT, GUARD)
else:
    B = GdbBackend(CFG, ARGS.target, PROJECT, GUARD)
SER = SerialPort(CFG.get("serial"))

server = _Server(name=f"target-debug-{ARGS.target}", instructions=(
    f"Debugger für {ARGS.target}. Ablauf: connect → flash → reset → run_until/halt → lesen. "
    "Ergebnisse enthalten überprüfte Zustände (verified, target_state). Schreibzugriffe nur auf RAM laut Konfiguration; "
    "gesperrte Register/Bereiche werden serverseitig abgelehnt."))


def _ann(read_only: bool, destructive: bool = False):
    if ToolAnnotations is None:
        return {}
    return {"annotations": ToolAnnotations(readOnlyHint=read_only, destructiveHint=destructive)}


def _run(fn, *a, **k) -> dict:
    try:
        res = fn(*a, **k)
        return {"ok": True, "result": res}
    except (ToolError, MiError, KeyError, ValueError) as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001 – unerwartete Fehler sichtbar machen statt Erfolg melden
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-800:]}


def _addr(x) -> int:
    return int(str(x), 0)


@server.tool(description="Verbindung herstellen (OpenOCD/GDB bzw. UDE starten) und Zielstatus melden.", **_ann(True))
def connect() -> dict:
    return _run(B.connect)


@server.tool(description="Verbindung trennen und Debugger-Prozesse beenden.", **_ann(True))
def disconnect() -> dict:
    return _run(B.disconnect)


@server.tool(description="Status: verbunden, Zielzustand (halted/running), aktueller Frame, zuletzt geflashtes Image.",
             **_ann(True))
def status() -> dict:
    return _run(B.status)


@server.tool(description="Firmware-Image (ELF/HEX/S-Record) flashen und verifizieren; danach ist das Ziel angehalten. "
                         "Das Image wird vorher gegen die Schreibsperre geprüft.", **_ann(False, True))
def flash(image: str, verify: bool = True) -> dict:
    return _run(B.flash, image, verify)


@server.tool(description="Reset. mode='halt' hält am Reset-Vektor an, mode='run' startet die Firmware. "
                         "Meldet den überprüften Zielzustand.", **_ann(True))
def reset(mode: str = "halt") -> dict:
    return _run(B.reset, mode)


@server.tool(description="Ziel anhalten und aktuellen Frame melden.", **_ann(True))
def halt() -> dict:
    return _run(B.halt)


@server.tool(description="Ausführung fortsetzen (überprüft, dass das Ziel läuft).", **_ann(True))
def resume() -> dict:
    return _run(B.resume)


@server.tool(description="Einzelschritt: kind = line | over | instruction | out.", **_ann(True))
def step(kind: str = "line") -> dict:
    return _run(B.step, kind)


@server.tool(description="Breakpoint setzen (Hardware): Funktionsname, datei.c:zeile oder *0xADRESSE.", **_ann(True))
def set_breakpoint(location: str, temporary: bool = False) -> dict:
    return _run(B.set_breakpoint, location, temporary)


@server.tool(description="Breakpoints auflisten (Nummer, Adresse, Funktion, Trefferzahl).", **_ann(True))
def list_breakpoints() -> dict:
    return _run(B.list_breakpoints)


@server.tool(description="Breakpoints löschen (ohne Nummern: alle).", **_ann(True))
def delete_breakpoints(numbers: list[int] | None = None) -> dict:
    return _run(B.delete_breakpoints, numbers)


@server.tool(description="Laufen lassen bis Breakpoint/optionaler location oder Timeout; liefert Stopgrund, Frame "
                         "und Backtrace. Bei Timeout wird angehalten.", **_ann(True))
def run_until(location: str | None = None, timeout_s: float = 5.0) -> dict:
    return _run(B.run_until, location, timeout_s)


@server.tool(description="Backtrace des angehaltenen Ziels.", **_ann(True))
def backtrace(max_frames: int = 10) -> dict:
    return _run(B.backtrace, max_frames)


@server.tool(description="CPU-Register lesen (ohne names: Standardauswahl laut Konfiguration).", **_ann(True))
def read_registers(names: list[str] | None = None) -> dict:
    return _run(B.read_registers, names)


@server.tool(description="Speicher lesen (address als 0x-Hex, length 1..4096 Bytes). Liefert Hex und 32-Bit-Wörter.",
             **_ann(True))
def read_memory(address: str, length: int = 16) -> dict:
    return _run(lambda: B.read_memory(_addr(address), int(length)))


@server.tool(description="Speicher schreiben (nur writable_ranges, z. B. RAM; size 1/2/4) mit Rücklese-Prüfung. "
                         "Gesperrte Register/Bereiche werden abgelehnt.", **_ann(False, True))
def write_memory(address: str, value: str, size: int = 4) -> dict:
    return _run(lambda: B.write_memory(_addr(address), _addr(value), int(size)))


@server.tool(description="Variable/Ausdruck lesen (nur lesend: Name, Feld, Index, Cast).", **_ann(True))
def read_variable(expression: str) -> dict:
    return _run(B.read_variable, expression)


@server.tool(description="Peripherieregister per Name aus der SVD lesen und in Bitfelder zerlegen. Register mit "
                         "Lese-Seiteneffekten werden übersprungen, außer allow_side_effects=true.", **_ann(True))
def read_peripheral(peripheral: str, register: str | None = None, allow_side_effects: bool = False) -> dict:
    return _run(B.read_peripheral, peripheral, register, allow_side_effects)


@server.tool(description="Fehleranalyse: hält an, liest Fault-/Syndromregister, gestapelten Rahmen und Backtrace "
                         "(Cortex-M dekodiert).", **_ann(True))
def fault_report() -> dict:
    return _run(B.fault_report)


@server.tool(description="Seriellen Port (VCP des Boards) für seconds lesen.", **_ann(True))
def serial_read(seconds: float = 1.0, max_bytes: int = 4096) -> dict:
    return _run(SER.read, seconds, max_bytes)


@server.tool(description="Auf seriellen Text warten, der dem Regex pattern entspricht (Timeout timeout_s).",
             **_ann(True))
def serial_expect(pattern: str, timeout_s: float = 5.0) -> dict:
    return _run(SER.expect, pattern, timeout_s)


@server.tool(description="Text an den seriellen Port senden (Eingabe für die Firmware).", **_ann(False))
def serial_write(data: str, newline: bool = True) -> dict:
    return _run(SER.write, data, newline)


if __name__ == "__main__":
    try:
        server.run("stdio")
    finally:
        try:
            B.disconnect()
        except Exception:  # noqa: BLE001
            pass
