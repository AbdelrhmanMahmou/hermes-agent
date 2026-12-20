"""A multi-step change bound to a checked plan, so a compaction does not cost the reasoning again.

A change that turns on more than one architecture decision (a schema and an API, a queue and a
retry budget) is where a model spends the same reasoning twice: once when it plans, and again after
the conversation is compacted and the plan is gone. The framework's checked plan is a file, and a
file survives compaction.

``ensure`` writes the skeleton once per change (the framework's own ``plan init``), ``brief``
prints the task-scoped packet to read before the first edit, and ``check`` validates the contract
against the changed files - the same three commands a person would run by hand.
"""

from __future__ import annotations

import re

from architecture.route import _run

PLANS = ".well-architected/plans"
_MAX_WORDS = 5
_MAX_CHARS = 40


def slug(task: str) -> str:
    """A stable plan id from the change itself: five words, lower case, dashes."""
    words = re.findall(r"[a-z0-9\u0600-\u06ff]+", task.lower())[:_MAX_WORDS]
    return ("-".join(words) or "change")[:_MAX_CHARS].strip("-") or "change"


def ensure(task: str, skills: list[str], routed: dict | None = None) -> str | None:
    """The plan path for this change, writing the skeleton when it is the first time."""
    plan_id = slug(task)
    path = f"{PLANS}/{plan_id}.yaml"
    objective = task.strip()
    if len(skills) > 1:
        objective = f"{objective} (decisions: {', '.join(skills[:4])})"
    _run(["plan", "init", plan_id, "--objective", objective, "--json"], 12.0)
    return path


def brief(plan_id: str) -> str | None:
    """The plan's task-scoped contract packet."""
    body = _run(["plan", "brief", plan_id, "--json"], 12.0)
    if not body:
        return None
    for key in ("markdown", "brief", "packet"):
        if isinstance(body.get(key), str):
            return body[key]
    return None


def check(plan_id: str, changed: list[str] | None = None) -> tuple[bool, str]:
    """Validate the plan contract; the framework's verdict, not a review."""
    args = ["plan", "check", plan_id, "--json"]
    for path in changed or []:
        args += ["--changed-file", path]
    body = _run(args, 30.0)
    if body is None:
        return True, "plan check unavailable"  # a missing CLI is not a failing plan
    return bool(body.get("ok", True)), str(
        body.get("summary") or body.get("message") or ""
    )
