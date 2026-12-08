#!/usr/bin/env python3
"""Prüft die Einrichtung für Kit und Debug-Server (für Windows gedacht, läuft überall).

Aufruf:  python tools/target_debug/check_setup.py               Werkzeuge/Pfade/Pakete prüfen
         python tools/target_debug/check_setup.py --smoke stm32g474re   zusätzlich mit Hardware verbinden
"""
import argparse
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ROOT = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or pathlib.Path(__file__).resolve().parents[2])
rows = []


def add(status, item, detail=""):
    rows.append((status, item, detail))


def exe_ok(path_or_name):
    if not path_or_name or "<" in str(path_or_name):
        return None
    p = pathlib.Path(path_or_name)
    return str(p) if p.is_file() else shutil.which(str(path_or_name))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", metavar="TARGET", help="mit Hardware verbinden, Status lesen, trennen")
    a = ap.parse_args()
    win = os.name == "nt"

    add("OK" if sys.version_info >= (3, 9) else "FEHLT", "Python ≥ 3.9", sys.version.split()[0])
    py3 = shutil.which("python3")
    if not py3:
        add("FEHLT", "Befehl 'python3'", "Hooks/Skills rufen python3 auf. Windows: im Python-Ordner python.exe nach python3.exe kopieren "
                                         "und App-Ausführungsaliase für python deaktivieren")
    elif win and "WindowsApps" in py3:
        add("WARN", "Befehl 'python3'", f"{py3} ist der Store-Alias – deaktivieren oder echtes python3.exe davor im PATH")
    else:
        add("OK", "Befehl 'python3'", py3)
    if win:
        b = shutil.which("bash")
        add("OK" if b and "Git" in b else "WARN", "Git Bash", b or "Git for Windows installieren (Bash-Werkzeug, quality_gates.sh)")
    for mod, pipname in (("mcp", "mcp"), ("pygdbmi", "pygdbmi"), ("serial", "pyserial")) + ((("win32com", "pywin32"),) if win else ()):
        add("OK" if importlib.util.find_spec(mod) else "FEHLT", f"Python-Paket {pipname}",
            "" if importlib.util.find_spec(mod) else f"pip install -r tools/target_debug/requirements.txt")

    cfg_path = ROOT / "config/target-debug.json"
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))["targets"]
    except (OSError, ValueError, KeyError) as e:
        add("FEHLT", "config/target-debug.json", str(e))
        cfg = {}
    ports = []
    try:
        from serial.tools import list_ports  # type: ignore
        ports = [p.device for p in list_ports.comports()]
    except ImportError:
        pass
    for name, t in cfg.items():
        pre = f"[{name}]"
        if t.get("backend") == "ude":
            add("INFO", f"{pre} Backend", "UDE (experimentell) – ude.progid gesetzt?" + (" ja" if t.get("ude", {}).get("progid") else " NEIN"))
        else:
            o = t.get("openocd")
            if o:
                add("OK" if exe_ok(o.get("exe")) else "FEHLT", f"{pre} OpenOCD", o.get("exe"))
            else:
                add("INFO", f"{pre} GDB-Server", f"extern: {t.get('gdb_remote')}")
            add("OK" if exe_ok(t.get("gdb", {}).get("exe")) else "FEHLT", f"{pre} GDB", t.get("gdb", {}).get("exe"))
        svd = t.get("svd")
        add("OK" if svd and pathlib.Path(svd).is_file() else "WARN", f"{pre} SVD", svd or "nicht gesetzt (read_peripheral aus)")
        port = (t.get("serial") or {}).get("port")
        if port:
            add("OK" if (not ports or port in ports) else "WARN", f"{pre} serieller Port", f"{port} (gefunden: {ports or '–'})")
        if not t.get("writable_ranges"):
            add("INFO", f"{pre} writable_ranges", "leer → write_memory gesperrt")
    for tool in ("clang-format", "clang-tidy", "cppcheck", "lizard", "gcovr", "diff-cover", "cmake", "git"):
        w = shutil.which(tool)
        add("OK" if w else "WARN", f"Werkzeug {tool}", w or "fehlt (Gate wird SKIP)")
    try:
        r = subprocess.run([sys.executable, str(ROOT / "tools/safety/test_guard.py")], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)}, timeout=120)
        last = (r.stdout.strip().splitlines() or ["?"])[-1]
        add("OK" if r.returncode == 0 else "FEHLT", "Schreibsperre-Testsuite", last)
    except (OSError, subprocess.TimeoutExpired) as e:
        add("FEHLT", "Schreibsperre-Testsuite", str(e))

    if a.smoke:
        sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        from support import Guard  # noqa: E402
        t = cfg[a.smoke]
        if t.get("backend") == "ude":
            from backend_ude import UdeBackend as Backend  # noqa: E402
        else:
            from backend_gdb import GdbBackend as Backend  # noqa: E402
        b = Backend(t, a.smoke, ROOT, Guard(ROOT, a.smoke))
        try:
            st = b.connect()
            add("OK", f"Rauchtest {a.smoke}", json.dumps({k: st.get(k) for k in ("target_state", "gdb_state", "frame")}, ensure_ascii=False))
            for line in st.get("openocd_info", [])[-6:]:
                add("INFO", "  OpenOCD", line)
        except Exception as e:  # noqa: BLE001
            add("FEHLT", f"Rauchtest {a.smoke}", str(e)[:600])
        finally:
            b.disconnect()

    w = max(len(r[1]) for r in rows)
    for s, item, detail in rows:
        print(f"{s:6} {item:<{w}}  {detail}")
    return 1 if any(r[0] == "FEHLT" for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
