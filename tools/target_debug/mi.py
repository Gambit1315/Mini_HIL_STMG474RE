"""Minimaler, plattformunabhängiger GDB/MI-Client.

Liest GDB-Ausgaben in einem Thread (läuft unter Windows ohne nicht-blockierende Pipes) und parst sie mit
pygdbmi. Jeder Befehl bekommt ein Token; asynchrone Zustandswechsel (*running/*stopped) werden mitgeführt.
"""
import os
import subprocess
import threading

from pygdbmi.gdbmiparser import parse_response


class MiError(RuntimeError):
    pass


def mi_quote(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


class MiSession:
    def __init__(self, gdb_exe: str, args=(), cwd=None):
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proc = subprocess.Popen([gdb_exe, "--interpreter=mi3", "--nx", "--quiet", *args],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", bufsize=1, cwd=cwd,
                                     creationflags=flags)
        self._cond = threading.Condition()
        self._token = 0
        self._results = {}
        self._seq = 0
        self.stream = []          # (seq, typ, text) – Konsolen-/Target-/Log-Ausgaben
        self.stop_seq = 0
        self.last_stop = {}
        self.state = "unknown"    # unknown | stopped | running | exited
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        for raw in self.proc.stdout:
            line = raw.rstrip("\r\n")
            if not line or line.strip() == "(gdb)":
                continue
            try:
                rec = parse_response(line)
            except Exception:  # unparsbare Zeile als Text behalten
                rec = {"type": "output", "payload": line, "message": None, "token": None}
            with self._cond:
                typ, msg = rec.get("type"), rec.get("message")
                if typ == "result" and rec.get("token") is not None:
                    self._results[rec["token"]] = rec
                    if msg == "running":
                        self.state = "running"
                elif typ == "notify" and msg == "stopped":
                    self.state, self.stop_seq, self.last_stop = "stopped", self.stop_seq + 1, rec.get("payload") or {}
                elif typ == "notify" and msg == "running":
                    self.state = "running"
                elif typ in ("console", "target", "log", "output"):
                    self._seq += 1
                    self.stream.append((self._seq, typ, str(rec.get("payload") or "")))
                    del self.stream[:-3000]
                self._cond.notify_all()
        with self._cond:
            self.state = "exited"
            self._cond.notify_all()

    def cmd(self, command: str, timeout: float = 15.0):
        """MI-Befehl senden; liefert (payload, Konsolenausgabe). Wirft MiError bei ^error/Timeout."""
        with self._cond:
            if self.state == "exited":
                raise MiError("GDB ist beendet")
            self._token += 1
            tok, mark = self._token, self._seq
            self.proc.stdin.write(f"{tok}{command}\n")
            self.proc.stdin.flush()
            if not self._cond.wait_for(lambda: tok in self._results or self.state == "exited", timeout):
                raise MiError(f"Zeitüberschreitung nach {timeout:.0f} s: {command}")
            if tok not in self._results:
                raise MiError("GDB wurde beendet")
            rec = self._results.pop(tok)
            out = "".join(t for (q, typ, t) in self.stream if q > mark and typ in ("console", "target", "output"))
        if rec.get("message") == "error":
            raise MiError((rec.get("payload") or {}).get("msg", "MI-Fehler"))
        return rec.get("payload") or {}, out

    def console(self, cli: str, timeout: float = 30.0) -> str:
        return self.cmd(f"-interpreter-exec console {mi_quote(cli)}", timeout)[1]

    def wait_stop(self, seq0: int, timeout: float) -> bool:
        with self._cond:
            return self._cond.wait_for(lambda: self.stop_seq > seq0 or self.state == "exited", timeout) \
                and self.state != "exited"

    def close(self):
        try:
            if self.state == "running":
                self.cmd("-exec-interrupt", 3)
            self.cmd("-gdb-exit", 3)
        except Exception:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(3)
        except Exception:
            self.proc.kill()
