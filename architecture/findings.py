"""The lane's findings as data, with the remedy the repository already names.

The loop does not invent a defect and does not scrape the human report. It runs the same
deterministic lane that blocks a commit (``python -m scripts.code_health --json``) and reads one
object per finding, so the defect it works on is one the repository already flags. The remedy is
the rule's own ``fix`` text from ``scripts/code_health/config.py``: the loop quotes the rule
instead of restating it in its own words.
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from architecture.route import REPO
from scripts.code_health.config import METRIC_FIX, RULES_BY_ID

LANE_TIMEOUT = 900.0


class LaneError(RuntimeError):
    """The lane could not be read, so there is no verdict to act on."""


def remedy(rule_id: str) -> str:
    """The repository's own remedy for a rule, or "" when the rule table names none."""
    if rule_id in METRIC_FIX:
        return METRIC_FIX[rule_id]
    rule = RULES_BY_ID.get(rule_id)
    return rule.fix if rule else ""


@dataclass(frozen=True)
class Finding:
    """One rule violation the lane reported, complete enough for a loop to act on."""

    rule: str
    path: str
    line: int
    scope: str
    detail: str
    remedy: str
    blocking: bool = True
    base: str = ""

    def task(self) -> str:
        """The sentence the router reads: the act, the rule and the file it lands in."""
        return f"fix {self.rule} ({self.detail}) in {self.path}"

    def missing(self) -> str | None:
        """What a loop needs and this finding does not carry; None when it is complete."""
        for value, reason in (
            (self.rule, "the finding names no rule"),
            (self.path, "the finding names no file"),
            (self.line, "the finding names no line"),
            (
                self.remedy,
                f"the rule table has no remedy for {self.rule or 'the rule'}",
            ),
        ):
            if not value:
                return reason
        return None


def parse(items: object, *, base: str = "") -> tuple[Finding, ...]:
    """Read the lane's JSON body. A body that is not a list is a lane error, never "no findings"."""
    if not isinstance(items, list):
        raise LaneError("the lane printed no findings list")
    found: list[Finding] = []
    for item in items:
        if not isinstance(item, dict) or item.get("allowed_reason"):
            continue
        rule = str(item.get("rule") or "")
        found.append(
            Finding(
                rule=rule,
                path=str(item.get("path") or ""),
                line=int(item.get("line") or 0),
                scope=str(item.get("scope") or ""),
                detail=str(item.get("detail") or ""),
                remedy=remedy(rule),
                blocking=bool(item.get("blocking", True)),
                base=base,
            )
        )
    return tuple(found)


def from_lane(
    *,
    root: Path = REPO,
    base: str,
    rule: str = "",
    path: str = "",
    timeout: float = LANE_TIMEOUT,
) -> tuple[Finding, ...]:
    """Run the blocking lane over the working tree and read what it reports for this selection."""
    done = subprocess.run(
        [sys.executable, "-m", "scripts.code_health", "--base", base, "--json"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        check=False,
    )
    if done.returncode not in (0, 1):
        tail = (done.stderr or done.stdout).strip().splitlines()[-3:]
        raise LaneError(f"the lane exited {done.returncode}: {' '.join(tail)}")
    try:
        items = json.loads(done.stdout or "[]")
    except ValueError as exc:
        raise LaneError(f"the lane's output is not JSON: {exc}") from exc
    return tuple(
        finding
        for finding in parse(items, base=base)
        if (not rule or finding.rule == rule) and (not path or finding.path == path)
    )


__all__ = ["Finding", "LaneError", "from_lane", "parse", "remedy"]
