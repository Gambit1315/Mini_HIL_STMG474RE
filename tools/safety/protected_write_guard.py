#!/usr/bin/env python3
"""Schreibsperre für produktionsrelevante, irreversible Register, Bits und Speicherbereiche.

Datenbasis: config/protected-targets.json (nur von Menschen änderbar).
Verwendet von: PreToolUse-Hook (.claude/hooks/guard_protected.py), Quality-Gate, Post-Edit-Hook,
und kann von einem MCP-Proxy oder Flash-Skript importiert werden.

CLI:
  protected_write_guard.py check-image <datei> [--target T] [--base ADDR]   ELF/HEX/SREC/BIN prüfen
  protected_write_guard.py check-source [dateien…] [--target T]             Quellcode prüfen (ohne Dateien: source_dirs)
  protected_write_guard.py check-write --address A [--value V] [--length N] [--target T]
  protected_write_guard.py list [--target T]
Exit: 0 = keine Befunde · 1 = deny-Befund · 3 = nur review/ask-Befunde · 2 = Bedienfehler
"""
import argparse
import json
import os
import pathlib
import re
import struct
import subprocess
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

RANK = {"allow": 0, "review": 1, "ask": 2, "deny": 3}
WRITE_TOOL_RE = re.compile(r"(write|set|poke|modify|program|flash|load|download|erase|fill|exec|command|cmd|run|"
                           r"script|gdb|monitor|tcl|eval|send|console|raw|lock|protect|option|otp|fuse)", re.I)
READ_TOOL_RE = re.compile(r"^(read|get|list|show|status|info|halt|resume|continue|step|break|watch|disas|symbol|"
                          r"connect|disconnect|reset|dump|backtrace|stack|registers?_read|describe|capture|export)", re.I)
ACTIVE_VERB_RE = re.compile(r"(write|set|poke|modify|program|flash|load|download|erase|fill|exec|command|cmd|run|"
                            r"script|gdb|monitor|tcl|eval|send|console|raw|lock|unlock|enable|disable|advance)", re.I)
MEMWRITE_TOOL_RE = re.compile(r"(write_?mem|mem\w*_?write|poke|write_?reg|reg\w*_?write|set_?reg|write_?word|"
                              r"write_?bytes|modify_?reg|set_?bits?|clear_?bits?)", re.I)
WRITE_VERB_RE = re.compile(r"(\bmw[wbhd]\b|\bset\b|\bwrite\w*|\bpoke\b|\bprogram\b|\bflash\b|\bfill\b|[^=!<>]=[^=])", re.I)
ADDR_KEY_RE = re.compile(r"(^|_)(addr|address|start|start_?address|dest|destination|location|target_?address)$", re.I)
VALUE_KEY_RE = re.compile(r"(^|_)(value|val|data|word|content|bytes|pattern)$", re.I)
LEN_KEY_RE = re.compile(r"(^|_)(len|length|size|count|nbytes|num_?bytes)$", re.I)
IMAGE_RE = re.compile(r"\.(elf|axf|out|hex|ihex|srec|s19|s28|s37|mot|bin)$", re.I)
HEXNUM_RE = re.compile(r"0[xX][0-9a-fA-F_]{4,10}")


def project_root() -> pathlib.Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return pathlib.Path(env)
    try:
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        return pathlib.Path(out.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return pathlib.Path.cwd()


ROOT = project_root()
DB_PATH = ROOT / "config" / "protected-targets.json"


def to_int(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        s = v.strip().replace("_", "")
        try:
            return int(s, 16) if s.lower().startswith("0x") else int(s, 10)
        except ValueError:
            return None
    return None


def load_db() -> dict:
    return json.loads(DB_PATH.read_text(encoding="utf-8"))


class Target:
    def __init__(self, name: str, spec: dict):
        self.name = name
        self.endian = "<" if spec.get("endianness", "little") == "little" else ">"
        self.regions = [dict(r, start=to_int(r["start"]), end=to_int(r["end"])) for r in spec.get("regions", [])]
        self.registers = [dict(r, address=to_int(r["address"]), mask=to_int(r.get("mask", "0xFFFFFFFF")))
                          for r in spec.get("registers", [])]
        self.constants = [dict(c, value=to_int(c["value"])) for c in spec.get("image_constants", [])]
        self.word_ranges = [dict(w, start=to_int(w["start"]), end=to_int(w["end"])) for w in spec.get("image_word_ranges", [])]
        self.source_patterns = [dict(p, rx=re.compile(p["regex"])) for p in spec.get("source_patterns", [])]
        self.command_patterns = [dict(p, rx=re.compile(p["regex"], re.I)) for p in spec.get("command_patterns", [])]
        self.allow = {to_int(v) for v in spec.get("review_allowlist", [])}


def get_target(db: dict, name: str = None) -> Target:
    name = name or db.get("project_target")
    if name not in db.get("targets", {}):
        raise SystemExit(f"Unbekanntes Target '{name}'. Verfügbar: {list(db.get('targets', {}))}")
    return Target(name, db["targets"][name])


def finding(policy: str, msg: str) -> dict:
    return {"policy": policy, "msg": msg}


def worst(findings: list) -> str:
    return max((f["policy"] for f in findings), key=lambda p: RANK[p], default="allow")


# ------------------------------------------------------------------ Adress-/Bitprüfung
def check_write(t: Target, addr: int, length: int = 4, value=None) -> list:
    out = []
    if addr is None:
        return out
    end = addr + max(length, 1) - 1
    for r in t.regions:
        if addr <= r["end"] and end >= r["start"]:
            out.append(finding(r["policy"], f"[{t.name}] Schreibzugriff 0x{addr:08X}..0x{end:08X} trifft "
                                            f"'{r['name']}' (0x{r['start']:08X}–0x{r['end']:08X}): {r['reason']}"))
    for g in t.registers:
        ga = g["address"]
        if addr <= ga + 3 and end >= ga:
            if g["mask"] == 0xFFFFFFFF or value is None:
                why = "Wert unbekannt" if (value is None and g["mask"] != 0xFFFFFFFF) else "Register gesperrt"
                out.append(finding(g["policy"], f"[{t.name}] {g['name']} (0x{ga:08X}): {why} – {g['reason']}"))
            else:
                shift = (ga - addr) * 8 if addr <= ga else 0
                v = (value >> shift) & 0xFFFFFFFF if t.endian == "<" else value
                hit = v & g["mask"]
                if hit:
                    bits = [b for b, n in g.get("bits", {}).items() if hit & (1 << n)]
                    out.append(finding(g["policy"], f"[{t.name}] {g['name']}: gesperrte Bits {bits or hex(hit)} "
                                                    f"im Wert 0x{value:08X} – {g['reason']}"))
    return out


# ------------------------------------------------------------------ Image-Parser
def parse_elf(data: bytes):
    is64, endian = data[4] == 2, "<" if data[5] == 1 else ">"
    if is64:
        phoff, shoff = struct.unpack_from(endian + "QQ", data, 32)
        phentsize, phnum, shentsize, shnum = struct.unpack_from(endian + "HHHH", data, 54)
    else:
        phoff, shoff = struct.unpack_from(endian + "II", data, 28)
        phentsize, phnum, shentsize, shnum = struct.unpack_from(endian + "HHHH", data, 42)
    segs = []
    for i in range(phnum):
        o = phoff + i * phentsize
        if is64:
            p_type, _, p_offset, _, p_paddr, p_filesz = struct.unpack_from(endian + "IIQQQQ", data, o)
        else:
            p_type, p_offset, _, p_paddr, p_filesz = struct.unpack_from(endian + "IIIII", data, o)
        if p_type == 1 and p_filesz > 0:
            segs.append((p_paddr, data[p_offset:p_offset + p_filesz]))
    if not segs:  # relocierbare Objekte: SHF_ALLOC-Sections
        for i in range(shnum):
            o = shoff + i * shentsize
            if is64:
                _, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from(endian + "IIQQQQ", data, o)
            else:
                _, sh_type, sh_flags, sh_addr, sh_offset, sh_size = struct.unpack_from(endian + "IIIIII", data, o)
            if sh_flags & 0x2 and sh_type != 8 and sh_size:
                segs.append((sh_addr, data[sh_offset:sh_offset + sh_size]))
    return segs


def parse_ihex(text: str):
    segs, base = [], 0
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith(":"):
            continue
        raw = bytes.fromhex(line[1:])
        n, addr, typ, payload = raw[0], (raw[1] << 8) | raw[2], raw[3], raw[4:4 + raw[0]]
        if typ == 0:
            a = base + addr
            if segs and segs[-1][0] + len(segs[-1][1]) == a:
                segs[-1] = (segs[-1][0], segs[-1][1] + payload)
            else:
                segs.append((a, payload))
        elif typ == 2:
            base = int.from_bytes(payload, "big") << 4
        elif typ == 4:
            base = int.from_bytes(payload, "big") << 16
        elif typ == 1:
            break
    return segs


def parse_srec(text: str):
    segs = []
    for line in text.splitlines():
        line = line.strip()
        if len(line) < 4 or line[0] != "S" or line[1] not in "123":
            continue
        alen = {"1": 2, "2": 3, "3": 4}[line[1]]
        raw = bytes.fromhex(line[2:])
        a, payload = int.from_bytes(raw[1:1 + alen], "big"), raw[1 + alen:-1]
        if segs and segs[-1][0] + len(segs[-1][1]) == a:
            segs[-1] = (segs[-1][0], segs[-1][1] + payload)
        else:
            segs.append((a, payload))
    return segs


def load_image(path: pathlib.Path, base=None):
    data = path.read_bytes()
    if data[:4] == b"\x7fELF":
        return parse_elf(data)
    head = data[:2].decode("ascii", errors="ignore")
    if head.startswith(":"):
        return parse_ihex(data.decode("ascii", errors="replace"))
    if head in ("S0", "S1", "S2", "S3"):
        return parse_srec(data.decode("ascii", errors="replace"))
    if base is not None:
        return [(base, data)]
    return None


def check_image(t: Target, path: pathlib.Path, base=None) -> list:
    if not path.is_file():
        return [finding("ask", f"Image '{path}' nicht gefunden – Inhalt nicht prüfbar")]
    try:
        segs = load_image(path, base)
    except (struct.error, ValueError, IndexError) as e:
        return [finding("ask", f"Image '{path.name}' nicht parsebar ({e}) – Inhalt nicht prüfbar")]
    if segs is None:
        return [finding("ask", f"Rohbinärdatei '{path.name}' ohne Basisadresse – Zieladresse nicht prüfbar")]
    out = []
    for addr, payload in segs:
        for f in check_write(t, addr, len(payload), None):
            if "Register" not in f["msg"]:
                out.append(finding(f["policy"], f"Image {path.name}: Segment " + f["msg"]))
        for c in t.constants:
            if c["value"] in t.allow:
                continue
            if c["value"].to_bytes(4, "little" if t.endian == "<" else "big") in payload:
                out.append(finding(c["policy"], f"Image {path.name}: enthält Konstante {c['name']} "
                                                f"(0x{c['value']:08X}) – {c['reason']}"))
        if t.word_ranges and len(payload) >= 4:
            n = len(payload) // 4
            for w in struct.unpack_from(f"{t.endian}{n}I", payload[:n * 4]):
                if w in t.allow:
                    continue
                for r in t.word_ranges:
                    if r["start"] <= w <= r["end"]:
                        out.append(finding(r["policy"], f"Image {path.name}: Datenwort 0x{w:08X} = {r['name']} "
                                                        f"(Firmware könnte diese Adresse beschreiben; Mensch prüfen)"))
    uniq = {(f["policy"], f["msg"]): f for f in out}
    return list(uniq.values())


# ------------------------------------------------------------------ Quellcode
def check_source(t: Target, files) -> list:
    out = []
    for f in files:
        p = pathlib.Path(f)
        p = p if p.is_absolute() else ROOT / p
        if not p.is_file():
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        rel = p.relative_to(ROOT).as_posix() if str(p).startswith(str(ROOT)) else str(p)
        for no, line in enumerate(text.splitlines(), 1):
            for sp in t.source_patterns:
                m = sp["rx"].search(line)
                if m and "PROTECTED-ACCESS-APPROVED" not in line:
                    out.append(finding(sp["policy"], f"{rel}:{no}: '{m.group(0)}' – {sp['reason']}"))
    return out


# ------------------------------------------------------------------ MCP-/Bash-Aufrufe
def walk(obj, key=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, str(k))
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, key)
        yield key, obj
    else:
        yield key, obj


def analyze_call(t: Target, tool_name: str, tool_input: dict) -> list:
    """Prüft einen Debugger-Aufruf. tool_name ohne mcp__server__-Präfix oder 'bash'."""
    out = []
    pairs = list(walk(tool_input))
    strings = [v for _, v in pairs if isinstance(v, str)]
    text = " ".join(strings)
    readonly = bool(READ_TOOL_RE.search(tool_name)) and not ACTIVE_VERB_RE.search(tool_name)
    writeish = not readonly and (bool(WRITE_TOOL_RE.search(tool_name)) or bool(WRITE_VERB_RE.search(text)))

    if not readonly:
        # Dateipfade nicht als Befehl werten (z. B. "build/otp_test.elf")
        cmd_text = " ".join(tok for s_ in strings for tok in s_.split() if "/" not in tok and not IMAGE_RE.search(tok))
        raw = f"{tool_name} {cmd_text}"
        norm = re.sub(r"[_\-]+", " ", raw)
        for cp in t.command_patterns:
            if cp["rx"].search(raw) or cp["rx"].search(norm):
                out.append(finding(cp["policy"], f"[{t.name}] Befehl/Werkzeug '{tool_name}': {cp['reason']}"))
        for g in t.registers:
            for alias in [g["name"]] + g.get("aliases", []):
                if writeish and re.search(rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])", text, re.I):
                    out.append(finding(g["policy"], f"[{t.name}] Register/Bit '{alias}' in schreibendem Aufruf – {g['reason']}"))
                    break

    addrs = [to_int(v) for k, v in pairs if ADDR_KEY_RE.search(k) and to_int(v) is not None]
    value = next((to_int(v) for k, v in pairs if VALUE_KEY_RE.search(k) and to_int(v) is not None), None)
    data_list = next((v for k, v in pairs if VALUE_KEY_RE.search(k) and isinstance(v, list)), None)
    length = next((to_int(v) for k, v in pairs if LEN_KEY_RE.search(k) and to_int(v)), None) \
        or (len(data_list) if data_list else 4)
    if writeish:
        for a in addrs:
            out += check_write(t, a, length, value)
        for s in strings:  # Adressen in Freitext-Befehlen (gdb, OpenOCD, Skripte)
            if not WRITE_VERB_RE.search(s):
                continue
            nums = [to_int(n) for n in HEXNUM_RE.findall(s)]
            for i, n in enumerate(nums):
                follow = nums[i + 1] if i + 1 < len(nums) else None
                out += check_write(t, n, 4, follow)

    base = addrs[0] if addrs else None
    for _, v in pairs:
        if isinstance(v, str):
            for cand in re.findall(r"[^\s'\"=]+", v):
                if IMAGE_RE.search(cand):
                    p = pathlib.Path(cand)
                    out += check_image(t, p if p.is_absolute() else ROOT / p, base)

    if writeish and MEMWRITE_TOOL_RE.search(tool_name) and not addrs and not out:
        out.append(finding("ask", f"[{t.name}] Schreibwerkzeug '{tool_name}' ohne auswertbare Adresse – nicht prüfbar"))
    return out


# ------------------------------------------------------------------ CLI
def report(findings: list) -> int:
    for f in findings:
        print(f"{f['policy'].upper():6} {f['msg']}")
    w = worst(findings)
    print(f"protected_write_guard: {len(findings)} Befund(e), schärfste Stufe: {w}")
    return {"allow": 0, "review": 3, "ask": 3, "deny": 1}[w]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check-image"); p.add_argument("file"); p.add_argument("--target"); p.add_argument("--base")
    p = sub.add_parser("check-source"); p.add_argument("files", nargs="*"); p.add_argument("--target")
    p = sub.add_parser("check-write"); p.add_argument("--address", required=True); p.add_argument("--value")
    p.add_argument("--length", default="4"); p.add_argument("--target")
    p = sub.add_parser("list"); p.add_argument("--target")
    a = ap.parse_args()
    db = load_db()
    t = get_target(db, a.target)
    if a.cmd == "check-image":
        return report(check_image(t, pathlib.Path(a.file), to_int(a.base) if a.base else None))
    if a.cmd == "check-source":
        files = a.files
        if not files:
            cfg = json.loads((ROOT / "config" / "agent-config.json").read_text(encoding="utf-8")).get("project", {})
            excl = set(cfg.get("excluded_dirs", []))
            files = [f for d in cfg.get("source_dirs", []) if (ROOT / d).is_dir()
                     for f in (ROOT / d).rglob("*") if f.suffix in (".c", ".h", ".s", ".S")
                     and not excl.intersection(f.relative_to(ROOT).parts)]
        return report(check_source(t, files))
    if a.cmd == "check-write":
        return report(check_write(t, to_int(a.address), to_int(a.length) or 4, to_int(a.value) if a.value else None))
    for r in t.regions:
        print(f"Bereich  0x{r['start']:08X}–0x{r['end']:08X}  {r['policy']:6} {r['name']}")
    for g in t.registers:
        print(f"Register 0x{g['address']:08X} Maske 0x{g['mask']:08X} {g['policy']:6} {g['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
