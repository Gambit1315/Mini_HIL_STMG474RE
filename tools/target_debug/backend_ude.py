"""EXPERIMENTELLES Backend: PLS UDE über das COM-Objektmodell (nur Windows, pywin32).

Verwendet nur in der PLS-Dokumentation genannte Funktionen des UDEDebugger-Objekts
(GetActiveCoreDebugger, LoadProgramFile, Go, Break, StepIn, ResetTarget, ReadMemory32, ReadRegister,
ReadVariable). Wie man von außen an die UDE-Instanz und den Workspace kommt (ProgID, Workspace öffnen),
ist versionsabhängig → in config/target-debug.json unter "ude" eintragen und mit der UDE-Hilfe
(„Object Model") prüfen. Nicht unterstützte Funktionen melden das ausdrücklich statt Erfolg vorzutäuschen.
"""
import hashlib
import pathlib

from backend_gdb import ToolError


class UdeBackend:
    def __init__(self, cfg: dict, target: str, project: pathlib.Path, guard):
        self.cfg, self.target, self.project, self.guard = cfg, target, project, guard
        self.u = cfg.get("ude", {})
        self.app = self.ws = self.dbg = None
        self.last_flash = None

    def connected(self) -> bool:
        return self.dbg is not None

    def connect(self) -> dict:
        try:
            import win32com.client  # type: ignore
        except ImportError:
            raise ToolError("pywin32 fehlt (pip install pywin32) – UDE-Backend nur unter Windows") from None
        progid = self.u.get("progid")
        if not progid:
            raise ToolError("ude.progid nicht konfiguriert – ProgID laut UDE-Hilfe eintragen")
        self.app = win32com.client.Dispatch(progid)
        ws_attr = self.u.get("workspace_attribute", "Workspace")
        self.ws = getattr(self.app, ws_attr)
        if self.u.get("workspace_file") and self.u.get("open_workspace_method"):
            getattr(self.app, self.u["open_workspace_method"])(self.u["workspace_file"])
            self.ws = getattr(self.app, ws_attr)
        self.dbg = self.ws.GetActiveCoreDebugger()
        return self.status()

    def disconnect(self) -> dict:
        self.app = self.ws = self.dbg = None
        return {"connected": False}

    def _need(self):
        if not self.connected():
            self.connect()

    def status(self) -> dict:
        return {"target": self.target, "backend": "ude (experimentell)", "connected": self.connected(),
                "last_flash": self.last_flash}

    def halt(self) -> dict:
        self._need(); self.dbg.Break()
        return {"state": "halt angefordert", "pc": self._pc()}

    def resume(self) -> dict:
        self._need(); self.dbg.Go()
        return {"state": "run angefordert", "verified": None}

    def step(self, kind: str = "line") -> dict:
        self._need()
        if kind != "line":
            raise ToolError("UDE-Backend: nur kind=line (StepIn) umgesetzt")
        self.dbg.StepIn()
        return {"pc": self._pc()}

    def reset(self, mode: str = "halt") -> dict:
        self._need(); self.dbg.ResetTarget()
        if mode == "run":
            self.dbg.Go()
        return {"mode": mode, "pc": self._pc() if mode == "halt" else None,
                "verified": None, "note": "Zustand über UDE nicht automatisch verifiziert"}

    def flash(self, image: str, verify: bool = True) -> dict:
        self._need()
        p = pathlib.Path(image)
        p = p if p.is_absolute() else self.project / p
        self.guard.check_image(p)
        ok = bool(self.dbg.LoadProgramFile(str(p)))
        sha = hashlib.sha256(p.read_bytes()).hexdigest()
        self.last_flash = {"image": str(p), "sha256": sha, "verified": None, "ok": ok}
        self.guard.log("server_flash", target=self.target, image=str(p), sha256=sha, verified=None, ok=ok)
        if not ok:
            raise ToolError("LoadProgramFile meldet Fehler")
        return {**self.last_flash, "note": "Verifikation laut UDE-Workspace-Einstellung (FLASH-Programmierung prüfen)"}

    def _pc(self):
        try:
            return hex(self.dbg.ReadRegister(self.u.get("pc_register", "PC")) & 0xFFFFFFFF)
        except Exception as e:  # noqa: BLE001
            return f"nicht lesbar ({e})"

    def read_memory(self, address: int, length: int = 16) -> dict:
        self._need()
        words = [self.dbg.ReadMemory32(hex(address + i)) & 0xFFFFFFFF for i in range(0, max(4, length), 4)]
        return {"address": f"0x{address:08X}", "words32": [f"0x{w:08X}" for w in words]}

    def read_variable(self, expression: str) -> dict:
        self._need()
        return {"expression": expression, "value": self.dbg.ReadVariable(expression)}

    def read_registers(self, names=None) -> dict:
        self._need()
        return {n: hex(self.dbg.ReadRegister(n) & 0xFFFFFFFF) for n in (names or ["PC", "LR", "MSR"])}

    def _unsupported(self, *_a, **_k):
        raise ToolError("Im UDE-Backend noch nicht umgesetzt (Objektmodell-Funktion in der UDE-Hilfe nachschlagen)")

    set_breakpoint = list_breakpoints = delete_breakpoints = backtrace = run_until = _unsupported
    write_memory = read_peripheral = fault_report = _unsupported
