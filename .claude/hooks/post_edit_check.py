#!/usr/bin/env python3
"""PostToolUse(Edit|Write): sofortiges Feedback zu clang-format und clang-tidy für geänderte C-Dateien.
Exit 2 + stderr → Claude sieht die Befunde direkt nach der Änderung und behebt sie."""
import json
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from _common import ROOT, config, read_input  # noqa: E402


def main() -> None:
    d = read_input()
    fp = (d.get("tool_input") or {}).get("file_path", "")
    if not fp.endswith((".c", ".h")):
        sys.exit(0)
    path = pathlib.Path(fp)
    if not path.is_absolute():
        path = ROOT / path
    if not path.is_file():
        sys.exit(0)
    try:
        rel = path.relative_to(ROOT).as_posix()
    except ValueError:
        sys.exit(0)
    cfg = config()
    proj = cfg.get("project", {})
    if any(part in rel.split("/") for part in proj.get("excluded_dirs", ["third_party", "build"])):
        sys.exit(0)

    problems = []
    if shutil.which("clang-format"):
        r = subprocess.run(["clang-format", "--dry-run", "-Werror", "--style=file", str(path)],
                           cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            problems.append(f"clang-format: Datei entspricht nicht .clang-format → `clang-format -i {rel}`")

    if shutil.which("clang-tidy") and rel.endswith(".c"):
        dbs = cfg.get("commands", {}).get("compile_commands", [])
        dbs = [dbs] if isinstance(dbs, str) else dbs
        db_dir = None
        for cand in dbs:
            p = ROOT / cand
            if p.is_file():
                try:
                    if any(pathlib.Path(e.get("file", "")).name == path.name for e in json.loads(p.read_text())):
                        db_dir = p.parent
                        break
                except json.JSONDecodeError:
                    continue
        if db_dir:
            r = subprocess.run(["clang-tidy", "-p", str(db_dir), "--quiet", str(path)],
                               cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=110)
            hits = [l.replace(str(ROOT) + "/", "") for l in r.stdout.splitlines() if ": warning:" in l or ": error:" in l]
            if hits:
                problems.append("clang-tidy:\n  " + "\n  ".join(hits[:15]))

    if problems:
        print(f"Automatische Prüfung nach Änderung von {rel}:\n" + "\n".join(problems), file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        sys.exit(0)
