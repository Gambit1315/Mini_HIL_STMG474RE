#!/usr/bin/env python3
"""Prüft Schichtabhängigkeiten, Vendor-Includes und verbotene Symbole in Firmware-Quellen.

Regeln kommen aus config/agent-config.json (project.layers, project.layer_allowed_includes,
project.vendor_include_regex, project.vendor_include_allowed_dirs, project.forbidden_symbols).
Aufruf: arch_check.py [--files f1 f2 ...]   (ohne --files: alle Dateien der source_dirs)
Exit 0 = keine Verstöße, 1 = Verstöße.
"""
import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

# Windows: Python schreibt in Pipes sonst im ANSI-Zeichensatz (cp1252) und stürzt bei Zeichen wie "→" ab.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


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
CFG = json.loads((ROOT / "config" / "agent-config.json").read_text(encoding="utf-8"))
P = CFG.get("project", {})
SOURCE_DIRS = P.get("source_dirs", ["app", "services", "drivers", "hal", "bsp"])
EXCLUDED = P.get("excluded_dirs", ["third_party", "build"])
ALLOWED = P.get("layer_allowed_includes", {})
LAYERS = sorted(ALLOWED.keys(), key=len, reverse=True)  # längster Präfix zuerst (hal/port vor hal)
VENDOR_RE = re.compile(P.get("vendor_include_regex", r"^$"), re.IGNORECASE)
VENDOR_OK = P.get("vendor_include_allowed_dirs", ["hal/port", "bsp"])
FORBIDDEN = P.get("forbidden_symbols", [])
FORBIDDEN_EXEMPT = P.get("forbidden_symbols_exempt_dirs", [])
FORBIDDEN_RE = re.compile(r"\b(" + "|".join(map(re.escape, FORBIDDEN)) + r")\s*\(") if FORBIDDEN else None
INCLUDE_RE = re.compile(r'^\s*#\s*include\s*([<"])([^>"]+)[>"]')
GOTO_RE = re.compile(r"\bgoto\b")


def layer_of(rel: str):
    for layer in LAYERS:
        if rel == layer or rel.startswith(layer + "/"):
            return layer
    return None


def is_excluded(rel: str) -> bool:
    parts = rel.split("/")
    return any(e in parts for e in EXCLUDED)


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def header_index():
    idx = {}
    for d in SOURCE_DIRS:
        base = ROOT / d
        if base.is_dir():
            for h in base.rglob("*.h"):
                rel = h.relative_to(ROOT).as_posix()
                if not is_excluded(rel):
                    idx.setdefault(h.name, []).append(rel)
    return idx


def all_files():
    for d in SOURCE_DIRS:
        base = ROOT / d
        if base.is_dir():
            for f in base.rglob("*"):
                if f.suffix in (".c", ".h"):
                    yield f.relative_to(ROOT).as_posix()


def check_file(rel: str, idx) -> list:
    errors = []
    layer = layer_of(rel)
    path = ROOT / rel
    if layer is None or is_excluded(rel) or not path.is_file():
        return errors
    raw = path.read_text(encoding="utf-8", errors="replace")
    for no, line in enumerate(raw.splitlines(), 1):
        m = INCLUDE_RE.match(line)
        if not m:
            continue
        name = m.group(2)
        base = pathlib.PurePosixPath(name).name
        candidates = idx.get(base, [])
        if candidates:
            ok_layers = ALLOWED.get(layer, [])
            cand_layers = {layer_of(c) for c in candidates}
            if "*" not in ok_layers and not any(cl in ok_layers for cl in cand_layers):
                errors.append(f"{rel}:{no}: Schicht '{layer}' darf '{name}' (Schicht {sorted(map(str, cand_layers))}) "
                              f"nicht einbinden; erlaubt: {ok_layers}")
        elif VENDOR_RE.search(base) and not any(rel.startswith(v + "/") for v in VENDOR_OK):
            errors.append(f"{rel}:{no}: Vendor-/Register-Header '{name}' nur in {VENDOR_OK} erlaubt")
    code = strip_comments(raw)
    exempt = any(rel.startswith(e + "/") for e in FORBIDDEN_EXEMPT)
    for no, line in enumerate(code.splitlines(), 1):
        if FORBIDDEN_RE and not exempt:
            fm = FORBIDDEN_RE.search(line)
            if fm:
                errors.append(f"{rel}:{no}: verbotenes Symbol '{fm.group(1)}' (CLAUDE.md §3)")
        if GOTO_RE.search(line):
            errors.append(f"{rel}:{no}: 'goto' ist nicht erlaubt (MISRA 15.1, Projektregel)")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--files", nargs="*", default=None, help="nur diese Dateien prüfen (relativ zum Projekt)")
    args = ap.parse_args()
    files = args.files if args.files is not None else list(all_files())
    files = [f for f in files if f.endswith((".c", ".h"))]
    idx = header_index()
    errors = [e for f in files for e in check_file(f, idx)]
    for e in errors:
        print("ERROR", e)
    print(f"arch_check: {len(files)} Dateien geprüft, {len(errors)} Verstöße")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
