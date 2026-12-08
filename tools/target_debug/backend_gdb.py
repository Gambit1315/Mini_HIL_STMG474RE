"""Backend: OpenOCD (oder ein externer GDB-Server) + GDB/MI.

STM32G474: OpenOCD mit ST-LINK oder ST-LINK_gdbserver, arm-none-eabi-gdb.
SPC584B:   OpenOCD aus SPC5Studio/AutoDevKit (Board-cfg + SVD), PowerPC-VLE-GDB.
Zustand und Reset laufen zusätzlich über den OpenOCD-Tcl-Port, damit Rückmeldungen überprüft sind
und nicht von GDBs synchronem Remote-Protokoll abhängen.
"""
import collections
import hashlib
import os
import pathlib
import re
import socket
import subprocess
import threading
import time

from mi import MiError, MiSession, mi_quote
from svd import Svd
import faults

LOCATION_RE = re.compile(r"^(\*0[xX][0-9a-fA-F]+|[A-Za-z_][\w:.]*|[\w./\\-]+\.(c|h|s|S|cpp):\d+)$")
EXPR_RE = re.compile(r"^(\(\s*[A-Za-z_][\w\s\*]*\)\s*)?[&\*]*[A-Za-z_][\w]*(\s*(\.|->)\s*[A-Za-z_]\w*|\s*\[\s*\d+\s*\])*$")


def fwd(path) -> str:
    return str(path).replace("\\", "/")


class ToolError(RuntimeError):
    """Fehler, der dem Agenten als verständliche Meldung zurückgegeben wird."""


class OpenOcd:
    def __init__(self, cfg: dict, cwd: str):
        self.cfg, self.log = cfg, collections.deque(maxlen=4000)
        self.gdb_port, self.tcl_port = int(cfg.get("gdb_port", 3333)), int(cfg.get("tcl_port", 6666))
        ports = ["-c", f"gdb_port {self.gdb_port}", "-c", f"tcl_port {self.tcl_port}", "-c", "telnet_port disabled"]
        args = [cfg["exe"]] + ports + list(cfg.get("args", []))
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", cwd=cwd, creationflags=flags)
        self._ready_rx = re.compile(cfg.get("ready_regex") or rf"\b{self.gdb_port}\b.*gdb|gdb.*\b{self.gdb_port}\b", re.I)
        self._ready = threading.Event()
        threading.Thread(target=self._reader, daemon=True).start()
        if not self._ready.wait(float(cfg.get("start_timeout_s", 20))) or self.proc.poll() is not None:
            tail = "\n".join(list(self.log)[-25:])
            self.stop()
            raise ToolError(f"OpenOCD nicht bereit (Port {self.gdb_port}). Letzte Ausgabe:\n{tail}")
        self.sock = socket.create_connection(("127.0.0.1", self.tcl_port), timeout=10)

    def _reader(self):
        for line in self.proc.stdout:
            line = line.rstrip()
            self.log.append(line)
            if self._ready_rx.search(line):
                self._ready.set()
        self._ready.set()

    def mark(self) -> int:
        return len(self.log)

    def since(self, mark: int) -> list:
        return list(self.log)[mark:] if mark <= len(self.log) else list(self.log)

    def tcl(self, command: str, timeout: float = 30.0) -> str:
        wrapped = f"set _c [catch {{{command}}} _r]; if {{$_c == 1}} {{set _o \"ERR:$_r\"}} else {{set _o \"OK:$_r\"}}"
        self.sock.settimeout(timeout)
        self.sock.sendall(wrapped.encode() + b"\x1a")
        buf = b""
        while not buf.endswith(b"\x1a"):
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ToolError("OpenOCD-Tcl-Verbindung getrennt")
            buf += chunk
        text = buf[:-1].decode("utf-8", errors="replace")
        if text.startswith("ERR:"):
            raise ToolError(f"OpenOCD: {text[4:].strip()}")
        return text[3:] if text.startswith("OK:") else text

    def state(self) -> str:
        try:
            return self.tcl("[target current] curstate", 5).strip()
        except Exception as e:  # noqa: BLE001
            return f"unbekannt ({e})"

    def stop(self):
        try:
            self.sock.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


class GdbBackend:
    def __init__(self, cfg: dict, target: str, project: pathlib.Path, guard):
        self.cfg, self.target, self.project, self.guard = cfg, target, project, guard
        self.endian = "big" if cfg.get("endianness") == "big" else "little"
        self.ocd, self.mi, self.svd = None, None, None
        self.last_flash = None
        self.writable = [(int(a, 16), int(b, 16)) for a, b in cfg.get("writable_ranges", [])]

    # ------------------------------------------------------------------ Verbindung
    def connected(self) -> bool:
        return self.mi is not None and self.mi.state != "exited"

    def connect(self) -> dict:
        if self.connected():
            return self.status()
        try:
            return self._connect()
        except Exception:
            self.disconnect()  # kein halb verbundener Zustand
            raise

    def _connect(self) -> dict:
        info = []
        ocfg = self.cfg.get("openocd")
        remote = self.cfg.get("gdb_remote")
        if ocfg:
            self.ocd = OpenOcd(ocfg, str(self.project))
            remote = f"localhost:{self.ocd.gdb_port}"
            info = [l for l in self.ocd.log if l.startswith(("Info", "Warn", "Error"))][-12:]
        elif not remote:
            raise ToolError("Weder 'openocd' noch 'gdb_remote' konfiguriert (config/target-debug.json)")
        g = self.cfg["gdb"]
        self.mi = MiSession(g["exe"], cwd=str(self.project))
        # Asynchroner MI-Modus: GDB nimmt Befehle (z. B. -exec-interrupt) auch an, während das Ziel läuft.
        # Ohne ihn lehnt ein synchrones Remote-Target jeden Befehl ab und "halt"/"reset" würden still scheitern.
        try:
            self.mi.cmd("-gdb-set mi-async on", 10)
        except MiError:
            self.mi.cmd("-gdb-set target-async on", 10)  # ältere GDB-Versionen
        for c in ["set confirm off", "set pagination off", "set width 0"] + list(g.get("init", [])):
            self.mi.console(c, 20)
        elf = self._elf()
        if elf:
            self.mi.cmd(f"-file-exec-and-symbols {mi_quote(fwd(elf))}", 60)
        self.mi.cmd(f"-target-select extended-remote {remote}", float(g.get("connect_timeout_s", 30)))
        self.mi.state = "stopped"
        for c in g.get("post_connect", []):
            self.mi.console(c, 30)
        if self.cfg.get("svd") and pathlib.Path(self.cfg["svd"]).is_file():
            self.svd = Svd(self.cfg["svd"])
        return {**self.status(), "openocd_info": info}

    def disconnect(self) -> dict:
        if self.mi:
            self.mi.close()
        if self.ocd:
            self.ocd.stop()
        self.mi = self.ocd = None
        return {"connected": False}

    def _need(self):
        if not self.connected():
            self.connect()

    def _elf(self):
        e = self.cfg.get("elf")
        p = (self.project / e) if e and not pathlib.Path(e).is_absolute() else (pathlib.Path(e) if e else None)
        return p if p and p.is_file() else None

    # ------------------------------------------------------------------ Zustand
    def _frame(self) -> dict:
        try:
            payload, _ = self.mi.cmd("-stack-info-frame", 10)
            f = payload.get("frame", {})
            return {"pc": f.get("addr"), "function": f.get("func"), "file": f.get("file"), "line": f.get("line")}
        except MiError as e:
            return {"error": str(e)}

    def status(self) -> dict:
        st = {"target": self.target, "backend": "openocd-gdb" if self.cfg.get("openocd") else "gdb-remote",
              "connected": self.connected(), "last_flash": self.last_flash}
        if self.connected():
            st["gdb_state"] = self.mi.state
            if self.ocd:
                st["target_state"] = self.ocd.state()
            if self.mi.state == "stopped":
                st["frame"] = self._frame()
        return st

    def _halted(self):
        if self.mi.state != "stopped":
            self.halt()

    def halt(self) -> dict:
        self._need()
        if self.mi.state == "running":
            seq = self.mi.stop_seq
            self.mi.cmd("-exec-interrupt", 10)
            if not self.mi.wait_stop(seq, 10):
                raise ToolError("Anhalten nicht bestätigt (kein *stopped von GDB)")
        return {"state": "halted", "frame": self._frame(), **({"target_state": self.ocd.state()} if self.ocd else {})}

    def resume(self) -> dict:
        self._need()
        if self.mi.state != "running":
            self.mi.cmd("-exec-continue", 10)
        time.sleep(0.2)
        st = self.ocd.state() if self.ocd else self.mi.state
        ok = st == "running"
        return {"state": "running" if ok else st, "verified": ok}

    def step(self, kind: str = "line") -> dict:
        self._need()
        self._halted()
        cmd = {"line": "-exec-step", "over": "-exec-next", "instruction": "-exec-step-instruction",
               "out": "-exec-finish"}.get(kind)
        if not cmd:
            raise ToolError("kind muss line|over|instruction|out sein")
        seq = self.mi.stop_seq
        self.mi.cmd(cmd, 10)
        if not self.mi.wait_stop(seq, 15):
            self.halt()
            return {"timed_out": True, "frame": self._frame()}
        return {"reason": self.mi.last_stop.get("reason"), "frame": self._frame()}

    def reset(self, mode: str = "halt") -> dict:
        self._need()
        if mode not in ("halt", "run"):
            raise ToolError("mode muss halt oder run sein")
        if self.ocd:
            was_running = self.mi.state == "running"
            seq = self.mi.stop_seq
            self.ocd.tcl("reset halt", 30)
            if was_running:
                self.mi.wait_stop(seq, 5)
            self.mi.state = "stopped"
            self.mi.console("maintenance flush register-cache", 10)
        else:
            self._halted()
            self.mi.console(f"monitor {self.cfg.get('reset_halt_monitor', 'reset halt')}", 30)
            self.mi.console("maintenance flush register-cache", 10)
        frame = self._frame()
        if mode == "run":
            return {"mode": "run", "reset_frame": frame, **self.resume()}
        st = self.ocd.state() if self.ocd else "halted"
        return {"mode": "halt", "frame": frame, "target_state": st, "verified": st == "halted" and "pc" in frame}

    # ------------------------------------------------------------------ Flashen
    def flash(self, image: str, verify: bool = True) -> dict:
        self._need()
        p = pathlib.Path(image)
        p = p if p.is_absolute() else self.project / p
        if not p.is_file():
            raise ToolError(f"Image nicht gefunden: {p}")
        self.guard.check_image(p)  # wirft bei Befund – serverseitige Schreibsperre
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if self.ocd and self.cfg.get("flash_method", "openocd-program") == "openocd-program":
            if self.mi.state == "running":
                self.halt()
            mark = self.ocd.mark()
            self.ocd.tcl(f"program {{{fwd(p)}}}" + (" verify" if verify else ""), float(self.cfg.get("flash_timeout_s", 180)))
            log = self.ocd.since(mark)
            verified = any("verified ok" in l.lower() for l in log) if verify else None
            errors = [l for l in log if l.startswith("Error")]
            self.ocd.tcl("reset halt", 30)
            self.mi.console("maintenance flush register-cache", 10)
        else:
            self._halted()
            out = self.mi.console(f"load {fwd(p)}", float(self.cfg.get("flash_timeout_s", 180)))
            verified, errors, log = None, [], out.splitlines()[-15:]
            if verify:
                cmp_ = self.mi.console("compare-sections", 120)
                verified = "MIS-MATCHED" not in cmp_ and "matched" in cmp_
                log += cmp_.splitlines()[-10:]
            self.mi.console(f"monitor {self.cfg.get('reset_halt_monitor', 'reset halt')}", 30)
            self.mi.console("maintenance flush register-cache", 10)
        if p.suffix.lower() in (".elf", ".axf", ".out"):
            self.mi.cmd(f"-file-exec-and-symbols {mi_quote(fwd(p))}", 60)
        ok = (verified is not False) and not errors
        self.last_flash = {"image": fwd(p), "sha256": sha, "verified": verified, "ok": ok}
        self.guard.log("server_flash", target=self.target, image=fwd(p), sha256=sha, verified=verified, ok=ok)
        if not ok:
            raise ToolError(f"Flashen fehlgeschlagen/nicht verifiziert: {errors[:5] or log[-8:]}")
        return {**self.last_flash, "state": "halted", "frame": self._frame()}

    # ------------------------------------------------------------------ Breakpoints / Ausführen
    def set_breakpoint(self, location: str, temporary: bool = False) -> dict:
        self._need()
        if not LOCATION_RE.match(location.strip()):
            raise ToolError("location: Funktionsname, Datei.c:Zeile oder *0xADRESSE")
        self._halted()
        flags = ("-t " if temporary else "") + ("-h " if self.cfg.get("hw_breakpoints", True) else "")
        payload, _ = self.mi.cmd(f"-break-insert {flags}{mi_quote(location.strip())}", 15)
        bp = payload.get("bkpt", {})
        return {"number": bp.get("number"), "location": location, "address": bp.get("addr"),
                "function": bp.get("func"), "file": bp.get("file"), "line": bp.get("line"), "temporary": temporary}

    def list_breakpoints(self) -> list:
        self._need()
        payload, _ = self.mi.cmd("-break-list", 10)
        body = payload.get("BreakpointTable", {}).get("body", [])
        return [{"number": b.get("number"), "address": b.get("addr"), "function": b.get("func"),
                 "line": b.get("line"), "hits": b.get("times"), "enabled": b.get("enabled")} for b in body]

    def delete_breakpoints(self, numbers=None) -> dict:
        self._need()
        self._halted()
        self.mi.cmd("-break-delete" + ("" if not numbers else " " + " ".join(str(int(n)) for n in numbers)), 10)
        return {"remaining": self.list_breakpoints()}

    def backtrace(self, max_frames: int = 10) -> list:
        self._need()
        self._halted()
        payload, _ = self.mi.cmd(f"-stack-list-frames 0 {max(0, int(max_frames) - 1)}", 15)
        return [{"level": f.get("level"), "pc": f.get("addr"), "function": f.get("func"), "file": f.get("file"),
                 "line": f.get("line")} for f in (x.get("frame", x) for x in payload.get("stack", []))]

    def run_until(self, location=None, timeout_s: float = 5.0) -> dict:
        self._need()
        self._halted()
        if location:
            self.set_breakpoint(location, temporary=True)
        seq = self.mi.stop_seq
        self.mi.cmd("-exec-continue", 10)
        hit = self.mi.wait_stop(seq, float(timeout_s))
        if not hit:
            self.halt()
        stop = self.mi.last_stop if hit else {}
        return {"timed_out": not hit, "reason": stop.get("reason"), "signal": stop.get("signal-name"),
                "frame": self._frame(), "backtrace": self.backtrace(6)}

    # ------------------------------------------------------------------ Speicher, Register, Variablen
    def _read(self, address: int, length: int) -> bytes:
        if self.mi.state == "stopped":
            payload, _ = self.mi.cmd(f"-data-read-memory-bytes 0x{address:X} {length}", 15)
            return bytes.fromhex("".join(m.get("contents", "") for m in payload.get("memory", [])))
        if self.ocd:  # Lesen bei laufendem Target über OpenOCD (Cortex-M: ohne Anhalten)
            vals = self.ocd.tcl(f"read_memory 0x{address:X} 8 {length}", 15).split()
            return bytes(int(v, 0) for v in vals)
        raise ToolError("Target läuft – erst halt aufrufen")

    def read_memory(self, address: int, length: int = 16) -> dict:
        self._need()
        if not 1 <= length <= 4096:
            raise ToolError("length 1..4096")
        data = self._read(address, length)
        words = [f"0x{int.from_bytes(data[i:i + 4], self.endian):08X}" for i in range(0, len(data) - 3, 4)]
        return {"address": f"0x{address:08X}", "hex": data.hex(), "words32": words[:64], "endianness": self.endian}

    def write_memory(self, address: int, value: int, size: int = 4) -> dict:
        self._need()
        if size not in (1, 2, 4):
            raise ToolError("size 1, 2 oder 4")
        end = address + size - 1
        if not any(a <= address and end <= b for a, b in self.writable):
            raise ToolError(f"0x{address:08X} liegt außerhalb writable_ranges (config/target-debug.json)")
        self.guard.check_write(address, size, value)
        self._halted()
        data = int(value).to_bytes(size, self.endian)
        self.mi.cmd(f"-data-write-memory-bytes 0x{address:X} {data.hex()}", 10)
        back = self._read(address, size)
        return {"address": f"0x{address:08X}", "written": data.hex(), "readback": back.hex(), "verified": back == data}

    def read_variable(self, expression: str) -> dict:
        self._need()
        if not EXPR_RE.match(expression.strip()):
            raise ToolError("Nur lesende Ausdrücke: Name, Feldzugriff, Index, Cast, &/*. Keine Zuweisungen/Aufrufe.")
        self._halted()
        payload, _ = self.mi.cmd(f"-data-evaluate-expression {mi_quote(expression.strip())}", 15)
        return {"expression": expression, "value": payload.get("value")}

    def read_registers(self, names=None) -> dict:
        self._need()
        self._halted()
        payload, _ = self.mi.cmd("-data-list-register-names", 10)
        all_names = payload.get("register-names", [])
        default = self.cfg.get("default_registers", ["pc", "sp", "lr"])
        want = [n.lower() for n in (names or default)]
        idx = [str(i) for i, n in enumerate(all_names) if n and n.lower() in want]
        if not idx:
            return {"error": "keine passenden Register", "available": [n for n in all_names if n][:80]}
        payload, _ = self.mi.cmd("-data-list-register-values x " + " ".join(idx), 10)
        return {all_names[int(v["number"])]: v.get("value") for v in payload.get("register-values", [])}

    def read_peripheral(self, peripheral: str, register=None, allow_side_effects: bool = False) -> dict:
        self._need()
        if not self.svd:
            raise ToolError("Keine SVD-Datei konfiguriert (config/target-debug.json → svd)")
        try:
            p, regs = self.svd.find(peripheral, register)
        except KeyError as e:
            raise ToolError(str(e)) from None
        out, skipped = {}, []
        for r in regs:
            if (r["read_action"] or any(f["read_action"] for f in r["fields"])) and not allow_side_effects:
                skipped.append(r["name"])
                continue
            addr, nbytes = p["base"] + r["offset"], max(1, r["size"] // 8)
            val = int.from_bytes(self._read(addr, nbytes), self.endian)
            out[r["name"]] = {"address": f"0x{addr:08X}", "value": f"0x{val:0{nbytes * 2}X}", "fields": Svd.decode(r, val)}
        res = {"peripheral": p["name"], "registers": out}
        if skipped:
            res["skipped_read_side_effects"] = skipped
        return res

    def fault_report(self) -> dict:
        self._need()
        self._halted()
        arch = self.cfg.get("arch", "cortex-m")
        regs = self.read_registers(self.cfg.get("fault_registers"))
        res = {"arch": arch, "registers": regs, "frame": self._frame(), "backtrace": self.backtrace(8)}
        if arch == "cortex-m":
            rd = lambda a: int.from_bytes(self._read(a, 4), "little")  # noqa: E731
            xpsr = int(str(regs.get("xpsr", "0")), 16) if regs.get("xpsr") else 0
            res["decoded"] = faults.decode_cortex_m(rd(faults.CFSR), rd(faults.HFSR), rd(faults.MMFAR), rd(faults.BFAR), xpsr)
            lr = int(str(regs.get("lr", "0")), 16) if regs.get("lr") else 0
            if (lr & 0xFFFFFF00) == 0xFFFFFF00:  # EXC_RETURN → gestapelten Rahmen lesen
                sp_name = "psp" if lr & 0x4 else "msp"
                spv = self.read_registers([sp_name]).get(sp_name)
                if spv:
                    fr = self._read(int(spv, 16), 32)
                    w = [int.from_bytes(fr[i:i + 4], "little") for i in range(0, 32, 4)]
                    res["stacked"] = {k: f"0x{v:08X}" for k, v in zip(["r0", "r1", "r2", "r3", "r12", "lr", "pc", "xpsr"], w)}
                    try:
                        res["stacked_pc_symbol"] = self.mi.console(f"info symbol 0x{w[6]:X}", 10).strip()
                    except MiError:
                        pass
        else:
            res["note"] = "Keine automatische Dekodierung für diese Architektur; Syndromregister laut Referenzhandbuch auswerten."
        return res
