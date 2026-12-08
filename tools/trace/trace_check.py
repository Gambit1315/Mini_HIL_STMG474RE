#!/usr/bin/env python3
"""Traceability-Prüfung: Requirements ↔ Code (@req) ↔ Tests (@verifies) ↔ HIL-Reports (Verdict).

Aufruf: trace_check.py [--require-hil] [--write]
  --require-hil  T-HIL-Requirements brauchen einen aktuellen HIL-Report mit "Verdict: PASS" (Phase P6/P7)
  --write        Matrix nach <verification_dir>/traceability.md schreiben
Geprüft werden nur Requirements mit Status approved; draft/changed erzeugen Warnungen.
Exit 0 = keine Fehler, 1 = Fehler.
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

ID = r"(?:SYS|SWE)-\d+"
HEAD_RE = re.compile(rf"^#{{2,4}}\s+({ID})\s*[:—–-]\s*(.*)$")
FIELD_RE = re.compile(r"^\s*[-*]\s*\*\*([A-Za-zÄÖÜäöü ]+):\*\*\s*(.*)$")
REQ_TAG_RE = re.compile(rf"@req\s+({ID}(?:\s*,\s*{ID})*)")
VER_TAG_RE = re.compile(rf"@verifies\s+({ID}(?:\s*,\s*{ID})*)")
METHODS = {"T-UNIT", "T-INT", "T-HIL", "A", "I", "D"}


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
CFG = json.loads((ROOT / "config" / "agent-config.json").read_text(encoding="utf-8")).get("project", {})


def parse_requirements(path: pathlib.Path) -> dict:
    reqs, cur = {}, None
    for line in path.read_text(encoding="utf-8").splitlines():
        h = HEAD_RE.match(line)
        if h:
            cur = {"id": h.group(1), "title": h.group(2).strip(), "verification": set(), "status": "draft", "refines": []}
            reqs[cur["id"]] = cur
            continue
        if line.startswith("#"):
            cur = None
            continue
        f = FIELD_RE.match(line)
        if cur and f:
            key, val = f.group(1).strip().lower(), f.group(2).strip()
            if key in ("verification", "verifikation"):
                cur["verification"] = {t for t in re.split(r"[\s,/|+]+", val.upper()) if t in METHODS}
            elif key == "status":
                cur["status"] = val.split()[0].lower() if val else "draft"
            elif key in ("refines", "verfeinert"):
                cur["refines"] = re.findall(ID, val)
    return reqs


def scan_tags(dirs, regex) -> dict:
    found = {}
    for d in dirs:
        base = ROOT / d
        if not base.is_dir():
            continue
        for f in base.rglob("*"):
            if f.suffix not in (".c", ".h", ".cpp", ".cc", ".py") or not f.is_file():
                continue
            rel = f.relative_to(ROOT).as_posix()
            for m in regex.finditer(f.read_text(encoding="utf-8", errors="replace")):
                for rid in re.findall(ID, m.group(1)):
                    found.setdefault(rid, set()).add(rel)
    return found


def scan_hil(vdir: pathlib.Path) -> dict:
    latest = {}
    if not vdir.is_dir():
        return latest
    for f in vdir.rglob("*.md"):
        text = f.read_text(encoding="utf-8", errors="replace")
        r = re.search(rf"^Requirement:\s*({ID})\s*$", text, re.M)
        v = re.search(r"^Verdict:\s*(PASS|FAIL|INCONCLUSIVE)\s*$", text, re.M)
        if r and v:
            mtime = f.stat().st_mtime
            if r.group(1) not in latest or mtime > latest[r.group(1)][0]:
                latest[r.group(1)] = (mtime, v.group(1), f.relative_to(ROOT).as_posix())
    return latest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--require-hil", action="store_true")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    req_file = ROOT / CFG.get("requirements_file", "docs/requirements/REQUIREMENTS.md")
    if not req_file.exists():
        print(f"ERROR Requirements-Datei fehlt: {req_file.relative_to(ROOT)}")
        return 1
    reqs = parse_requirements(req_file)
    impl = scan_tags(CFG.get("source_dirs", []), REQ_TAG_RE)
    tests = scan_tags(CFG.get("test_dirs", ["tests"]), VER_TAG_RE)
    hil = scan_hil(ROOT / CFG.get("verification_dir", "docs/verification"))
    refined_by = {}
    for r in reqs.values():
        for parent in r["refines"]:
            refined_by.setdefault(parent, []).append(r["id"])

    errors, warnings, rows = [], [], []
    for rid in sorted(set(impl) | set(tests)):
        if rid not in reqs:
            errors.append(f"Tag verweist auf unbekannte ID {rid} in {sorted(impl.get(rid, set()) | tests.get(rid, set()))}")
    for rid, r in sorted(reqs.items()):
        m, ok = r["verification"], True
        if r["status"] != "approved":
            warnings.append(f"{rid} hat Status '{r['status']}' (nicht geprüft)")
            rows.append((rid, r["status"], m, impl.get(rid), tests.get(rid), hil.get(rid), "–"))
            continue
        if not m:
            errors.append(f"{rid}: keine gültige Verifikationsmethode")
            ok = False
        if m & {"T-UNIT", "T-INT"} and not tests.get(rid):
            errors.append(f"{rid}: kein Test mit @verifies {rid}")
            ok = False
        if rid.startswith("SWE") and not m <= {"A", "I"} and not impl.get(rid):
            errors.append(f"{rid}: keine Implementierung mit @req {rid}")
            ok = False
        if "T-HIL" in m:
            h = hil.get(rid)
            if args.require_hil and (h is None or h[1] != "PASS"):
                errors.append(f"{rid}: kein HIL-Report mit Verdict: PASS" + (f" (letzter: {h[1]} in {h[2]})" if h else ""))
                ok = False
        if rid.startswith("SYS") and rid not in refined_by and "T-HIL" not in m:
            warnings.append(f"{rid}: weder durch SWE verfeinert noch per HIL verifiziert")
        rows.append((rid, r["status"], m, impl.get(rid), tests.get(rid), hil.get(rid), "OK" if ok else "FEHLT"))

    for w in warnings:
        print("WARN ", w)
    for e in errors:
        print("ERROR", e)

    if args.write:
        out = ROOT / CFG.get("verification_dir", "docs/verification") / "traceability.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# Traceability-Matrix", "", "| ID | Status | Verifikation | Code | Tests | HIL | Ergebnis |",
                 "|---|---|---|---|---|---|---|"]
        for rid, st, m, im, te, h, res in rows:
            hil_txt = f"{h[1]} ({h[2]})" if h else "–"
            lines.append(f"| {rid} | {st} | {', '.join(sorted(m)) or '–'} | {len(im or [])} Datei(en) | "
                         f"{len(te or [])} Datei(en) | {hil_txt} | {res} |")
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Matrix geschrieben: {out.relative_to(ROOT)}")

    approved = sum(1 for r in reqs.values() if r["status"] == "approved")
    print(f"trace_check: {len(reqs)} Requirements ({approved} approved), {len(errors)} Fehler, {len(warnings)} Warnungen")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
