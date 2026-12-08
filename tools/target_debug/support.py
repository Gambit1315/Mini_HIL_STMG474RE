"""Schreibsperre-Brücke (protected_write_guard des Projekts) und serielle Schnittstelle (VCP)."""
import collections
import datetime as dt
import importlib.util
import json
import pathlib
import re
import threading
import time

from backend_gdb import ToolError


class Guard:
    """Serverseitige Schreibsperre. Fail-closed: ohne Modul/Konfiguration keine schreibenden Aktionen."""

    def __init__(self, project: pathlib.Path, target: str):
        self.project, self.target = project, target
        self.events = project / ".agent" / "events.jsonl"
        self.pwg = self.t = None
        self.error = None
        try:
            spec = importlib.util.spec_from_file_location("pwg", project / "tools/safety/protected_write_guard.py")
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            db = json.loads((project / "config/protected-targets.json").read_text(encoding="utf-8"))
            self.pwg, self.t = mod, mod.get_target(db, target)
        except Exception as e:  # noqa: BLE001
            self.error = f"Schreibsperre nicht ladbar: {e}"

    def _enforce(self, findings: list):
        if self.error:
            raise ToolError(self.error + " – schreibende Aktionen gesperrt (fail-closed)")
        if findings:
            worst = self.pwg.worst(findings)
            self.log("server_guard_block", target=self.target, worst=worst, findings=[f["msg"] for f in findings[:8]])
            raise ToolError("Schreibsperre (config/protected-targets.json): " + "; ".join(f["msg"] for f in findings[:5])
                            + " → nicht umgehen; ggf. Eskalation E-SAFE, ein Mensch führt die Aktion selbst aus.")

    def check_image(self, path: pathlib.Path):
        if self.error:
            self._enforce([])
        self._enforce(self.pwg.check_image(self.t, path))

    def check_write(self, address: int, size: int, value: int):
        if self.error:
            self._enforce([])
        self._enforce(self.pwg.check_write(self.t, address, size, value))

    def log(self, kind: str, **data):
        try:
            self.events.parent.mkdir(exist_ok=True)
            with self.events.open("a", encoding="utf-8") as f:
                ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                f.write(json.dumps({"ts": ts, "source": "debug-server", "kind": kind, **data}, ensure_ascii=False) + "\n")
        except OSError:
            pass


class SerialPort:
    """Virtueller COM-Port des Boards; liest im Hintergrund in einen Puffer."""

    def __init__(self, cfg: dict):
        self.cfg, self.ser, self.buf = cfg or {}, None, collections.deque(maxlen=200_000)
        self._lock = threading.Lock()

    def open(self):
        if self.ser:
            return
        try:
            import serial  # type: ignore
        except ImportError:
            raise ToolError("pyserial fehlt (pip install pyserial)") from None
        if not self.cfg.get("port"):
            raise ToolError("serial.port nicht konfiguriert (z. B. COM5)")
        self.ser = serial.Serial(self.cfg["port"], int(self.cfg.get("baud", 115200)), timeout=0.1)
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while self.ser:
            try:
                data = self.ser.read(4096)
            except Exception:  # noqa: BLE001
                break
            if data:
                with self._lock:
                    self.buf.extend(data)

    def _take(self, n=None) -> bytes:
        with self._lock:
            n = len(self.buf) if n is None else min(n, len(self.buf))
            return bytes(self.buf.popleft() for _ in range(n))

    def read(self, seconds: float = 1.0, max_bytes: int = 4096) -> dict:
        self.open()
        time.sleep(max(0.0, min(seconds, 30.0)))
        data = self._take(max_bytes)
        return {"bytes": len(data), "text": data.decode("utf-8", errors="replace")}

    def expect(self, pattern: str, timeout_s: float = 5.0) -> dict:
        self.open()
        rx, seen, end = re.compile(pattern), b"", time.time() + min(timeout_s, 120.0)
        while time.time() < end:
            seen += self._take()
            m = rx.search(seen.decode("utf-8", errors="replace"))
            if m:
                return {"matched": True, "match": m.group(0), "elapsed_s": round(timeout_s - (end - time.time()), 3),
                        "text_tail": seen.decode("utf-8", errors="replace")[-500:]}
            time.sleep(0.05)
        return {"matched": False, "text_tail": seen.decode("utf-8", errors="replace")[-500:]}

    def write(self, data: str, newline: bool = True) -> dict:
        self.open()
        payload = (data + ("\r\n" if newline else "")).encode()
        self.ser.write(payload)
        return {"written_bytes": len(payload)}
