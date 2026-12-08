#!/usr/bin/env python3
"""PreToolUse-Hook für Subagenten: begrenzt Lese-/Schreibpfade je Profil.

--profile test-designer : darf Implementierungsdateien (*.c in source_dirs) nicht lesen (Black-Box),
                          schreibt nur unter test_dirs und verification_dir
--profile hil-verifier  : schreibt nur unter verification_dir, .agent/ und board-knowledge/references/learned.md
--profile read-only     : schreibt gar nicht
"""
import argparse
import pathlib
import re
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from _common import ROOT, config, decide, fail_closed, read_input  # noqa: E402


def rel_of(p: str) -> str:
    if not p:
        return ""
    path = pathlib.Path(p)
    try:
        return (path if path.is_absolute() else ROOT / path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True, choices=["test-designer", "hil-verifier", "read-only"])
    prof = ap.parse_args().profile
    d = read_input()
    tool, ti = d.get("tool_name", ""), d.get("tool_input") or {}
    proj = config().get("project", {})
    src = proj.get("source_dirs", [])
    vdir = proj.get("verification_dir", "docs/verification")

    if tool in ("Read", "Grep", "Glob") and prof == "test-designer":
        target = rel_of(ti.get("file_path") or ti.get("path") or "")
        pattern = " ".join(str(ti.get(k, "")) for k in ("glob", "pattern", "include"))
        impl = any(target == s or target.startswith(s + "/") for s in src)
        if impl and (target.endswith(".c") or (tool != "Read" and re.search(r"\*\.c\b|\.c\}|\.c$", pattern))):
            decide("PreToolUse", "deny",
                   "Black-Box-Prinzip: der test-designer liest keine Implementierungsdateien (*.c). "
                   "Verwende Requirements, öffentliche Header (*.h) und Fakes.")
        sys.exit(0)

    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        target = rel_of(ti.get("file_path") or ti.get("notebook_path") or "")
        allowed = {"test-designer": proj.get("test_dirs", ["tests"]) + [vdir],
                   "hil-verifier": [vdir, ".agent", ".claude/skills/board-knowledge/references"],
                   "read-only": []}[prof]
        if not any(target == a or target.startswith(a.rstrip("/") + "/") for a in allowed):
            decide("PreToolUse", "deny",
                   f"Profil '{prof}' darf nur unter {allowed or 'keinem Pfad'} schreiben, nicht '{target}'. "
                   "Codeänderungen macht der Hauptagent.")
    sys.exit(0)


if __name__ == "__main__":
    fail_closed(main)
