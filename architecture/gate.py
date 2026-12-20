"""The repository gate, run before a push: the framework's checks beside the repository's own.

``.well-architected/gate.yaml`` is the configuration: which paths are in scope and which smoke
entries run. ``scripts/check`` stays the blocking lint lane; this is the second gate the framework
adds, and a failure here stops the push the same way a lint failure does.

The gate runs in the checkout's own environment (``scripts/run-in-hermes-env``), because its smoke
entries call ``python -m pytest`` and the system interpreter has neither the test dependencies nor a
new enough version.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from architecture.route import REPO, cli_ready, wa_script


@dataclass(frozen=True)
class Verdict:
    """What the gate said: it ran or it did not, and whether it passed."""

    ok: bool
    ran: bool
    detail: str = ""


def check(
    *, mode: str = "branch", base: str | None = None, timeout: float = 900.0
) -> Verdict:
    """Run the configured gate. Not-built is not a failure; a finding is."""
    if not cli_ready():
        return Verdict(
            ok=True, ran=False, detail="the framework CLI is not built in this checkout"
        )
    args = [sys.executable, str(wa_script()), "gate", "check", "--mode", mode, "--json"]
    if base:
        args += ["--base", base]
    try:
        done = subprocess.run(
            args,
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return Verdict(ok=False, ran=True, detail=f"the gate could not run: {exc}")
    if done.returncode == 0 and not done.stdout.strip():
        return Verdict(ok=True, ran=True)
    body: dict | None = None
    try:
        body = json.loads(done.stdout)
    except (ValueError, TypeError):
        body = None
    # The CLI exits 0 in commit mode even when a smoke entry failed, so the report decides, not the
    # exit code: a gate that reads its verdict off the process status is a gate that passes.
    ok = (
        bool(body.get("ok"))
        if isinstance(body, dict) and "ok" in body
        else done.returncode == 0
    )
    if ok:
        return Verdict(ok=True, ran=True)
    tail = (done.stdout + done.stderr).strip().splitlines()
    return Verdict(ok=False, ran=True, detail="\n".join(tail[-25:]))


def main(argv: list[str] | None = None) -> int:
    """CLI entry for the pre-push path: exit 1 on a finding, 0 when the gate passes or cannot run."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m architecture.gate", description=__doc__
    )
    parser.add_argument(
        "--mode", default="branch", choices=("commit", "branch", "scope")
    )
    parser.add_argument("--base", default=None, help="base revision for branch mode")
    args = parser.parse_args(argv)
    verdict = check(mode=args.mode, base=args.base)
    if not verdict.ran:
        print(f"architecture.gate: {verdict.detail}")
        return 0
    if not verdict.ok:
        print(
            "architecture.gate: the framework gate failed\n" + verdict.detail,
            file=sys.stderr,
        )
        return 1
    print("architecture.gate: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
