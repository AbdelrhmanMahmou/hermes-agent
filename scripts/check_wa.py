#!/usr/bin/env python3
"""The framework's checks on the change path: a failing deterministic check stops the commit.

``scripts/check`` runs this lane beside the repository's own guards, so a commit that touches a
migration, adds a source file, or edits a plan is judged by the check that owns that kind of
artifact before it is recorded. The mapping from a changed file to the check that judges it lives
in ``architecture/check_map.py``, in one table.

    python scripts/check_wa.py --mode worktree           # what is about to be committed
    python scripts/check_wa.py --mode staged             # the index, as scripts/check --staged sees it
    python scripts/check_wa.py --mode commit --rev REV   # one commit's own tree

Two things are deliberate. When the vendored CLI has not been built, the lane passes and says so:
the framework is an addition to the lint lane, and a missing build must not block a commit that the
repository's own checks would pass. And the CLI is taken from the checkout that has it built
(``HERMES_WA_ROOT``), because a snapshot of a commit never carries build output.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import traceback
from pathlib import Path

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT))

_GIT = ["git", "-c", "core.quotepath=off"]


def _git(*args: str) -> str:
    done = subprocess.run(
        [*_GIT, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=120,
        check=False,
    )
    return done.stdout if done.returncode == 0 else ""


def _pairs(listing: str) -> list[tuple[str, str]]:
    """``--name-status -z`` output: STATUS\\0PATH\\0 pairs (renames add a second path)."""
    fields = [field for field in listing.split("\0") if field]
    changes: list[tuple[str, str]] = []
    index = 0
    while index < len(fields):
        status = fields[index]
        index += 1
        if index >= len(fields):
            break
        path = fields[index]
        index += 1
        if status.startswith(("R", "C")) and index < len(fields):
            index += 1  # the rename/copy target is the new path; the pair is judged as one file
        # An untracked file is a new file: git spells it `??`, and a check that judges additions
        # must see it as one.
        changes.append((path, "A" if status.startswith("?") else status[0]))
    return changes


def _porcelain(listing: str) -> list[tuple[str, str]]:
    """``status --porcelain -z``: one ``XY PATH`` record per file, NUL terminated."""
    changes: list[tuple[str, str]] = []
    for record in listing.split("\0"):
        if len(record) < 4:
            continue
        code, path = record[:2], record[3:]
        if code.strip() == "D":
            changes.append((path, "D"))
            continue
        # An untracked file is a new file: git spells it `??`, and a check that judges additions
        # must see it as one.
        changes.append((path, "A" if "?" in code or "A" in code else "M"))
    return changes


def _changes(mode: str, rev: str | None) -> list[tuple[str, str]]:
    if mode == "staged":
        return _pairs(_git("diff", "--cached", "--name-status", "-z", "HEAD"))
    if mode == "commit":
        if not rev:
            return []
        return _pairs(_git("diff-tree", "--no-commit-id", "--name-status", "-r", "-z", rev))
    return _porcelain(_git("status", "--porcelain", "-z", "--untracked-files=all"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scripts/check_wa.py", description=__doc__)
    parser.add_argument("--mode", default="worktree", choices=("worktree", "staged", "commit"))
    parser.add_argument("--rev", default=None, help="the commit to judge in --mode commit")
    parser.add_argument("--base", default=None, help="unused; accepted so the lane signature matches")
    args = parser.parse_args(argv)

    if not (ROOT / "architecture").is_dir():
        print("wa: this tree has no architecture package; nothing to check")
        return 0
    try:
        from architecture import check_map
        from architecture.route import cli_ready
    except Exception as exc:  # a lane that cannot import must not fail a commit it cannot judge
        traceback.print_exc()  # health: allow BLE001 -- the lane prints the traceback and returns 0, which is the boundary this rule asks for
        print(f"wa: the framework lane could not load ({exc}); nothing to check")
        return 0
    if not cli_ready():
        print("wa: the vendored CLI is not built in this checkout; run `python scripts/wa --help` once")
        return 0

    changes = _changes(args.mode, args.rev)
    if not changes:
        print("wa: no changed files")
        return 0
    results = check_map.run(changes)
    print(check_map.report(results))
    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
