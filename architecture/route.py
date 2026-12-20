"""Which skill owns this change, and the brief that comes with it.

Two deterministic answers from the vendored CLI (``scripts/wa``):

* ``check plan "<the change>"`` routes the task and returns the owning skill, the checks it ships
  and the exact commands to run them;
* ``skills brief <skill>`` returns the sections of that skill that change a decision - about a
  third of the file, measured by the framework itself (``tokens`` beside ``full_tokens``).

Both are cached under ``.well-architected/cache/route``, so asking again costs one file read and no
process. Nothing here calls a model; that is the point of the framework being deterministic.

The CLI is a Node package built from the vendored lockfile on first use. A turn must not wait for
that build, so ``owner_for`` answers None until the CLI has been built once (``python scripts/wa
--help``, ``just wa``, or the first ``scripts/check`` run does it). Silence is the correct answer:
the turn then runs exactly as it would have.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def wa_root() -> Path:
    """The checkout whose built CLI is used: an override, else this one.

    Resolved at call time, not at import: a module constant would freeze the launch profile's
    value, and the environment it reads is the caller's, not the module's.
    """
    return Path(
        os.environ.get("HERMES_WA_ROOT") or REPO
    )  # health: allow HX002 -- a checkout-path override for the vendored CLI, not a behavioural setting; tests point it at a fixture


def wa_script() -> Path:
    return wa_root() / "scripts" / "wa"


def cli_path() -> Path:
    return (
        wa_root()
        / "vendor"
        / "well-architected"
        / "packages"
        / "cli"
        / "dist"
        / "cli.js"
    )


def cache_dir() -> Path:
    return REPO / ".well-architected" / "cache" / "route"


# A brief is the rule and its decision table, not the whole skill: ~1.2k tokens against ~4.5k.
BRIEF_BUDGET = 1200
ROUTE_TIMEOUT = 12.0
BRIEF_TIMEOUT = 12.0
CACHE_TTL_S = 14 * 24 * 60 * 60


@dataclass(frozen=True)
class Check:
    """One deterministic check a skill ships, with the command that runs it."""

    id: str
    summary: str
    command: str


@dataclass(frozen=True)
class Owner:
    """The skill that owns a change, its brief, and what will decide whether the change is right."""

    skill: str
    category: str
    checks: tuple[Check, ...]
    also: tuple[str, ...] = ()
    brief: str = ""
    brief_tokens: int = 0
    full_tokens: int = 0
    plan: str | None = None
    commands: tuple[str, ...] = field(default_factory=tuple)
    ambiguous: bool = False


def cli_ready() -> bool:
    """True once the vendored CLI has been built; a turn never waits for the build."""
    return cli_path().is_file()


def _run(args: list[str], timeout: float) -> dict | None:
    """One CLI call, its JSON body, or None. Never raises: a router that fails is a silent router."""
    if not cli_ready():
        return None
    env = {**os.environ, "NO_COLOR": "1", "CI": "1"}
    try:
        done = subprocess.run(
            [sys.executable, str(wa_script()), *args],
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
            env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode not in (0, 1):
        return None
    try:
        return json.loads(done.stdout)
    except (ValueError, TypeError):
        return None


def _cached(kind: str, key: str) -> dict | None:
    path = cache_dir() / kind / f"{key}.json"
    try:
        if time.time() - path.stat().st_mtime > CACHE_TTL_S:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _remember(kind: str, key: str, body: dict) -> None:
    path = cache_dir() / kind / f"{key}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # a cache that cannot be written costs a second call, never the turn


def _key(*parts: object) -> str:
    raw = "\x00".join(str(part) for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def route(task: str) -> dict | None:
    """``check plan``: the owning skill, its checks and their commands. Cached."""
    key = _key("plan", task.strip().lower())
    body = _cached("plan", key)
    if body is None:
        body = _run(["check", "plan", task, "--json"], ROUTE_TIMEOUT)
        if (
            not body
            or body.get("status") not in {"matched", "ambiguous"}
            or not body.get("skills")
        ):
            return None
        _remember("plan", key, body)
    return body


def brief(skill: str, budget: int = BRIEF_BUDGET) -> dict | None:
    """``skills brief``: the sections that change a decision. Cached per skill and budget."""
    key = _key("brief", skill, budget)
    body = _cached("brief", key)
    if body is None:
        body = _run(
            ["skills", "brief", skill, "--budget", str(budget), "--json"], BRIEF_TIMEOUT
        )
        if not body or not body.get("markdown"):
            return None
        _remember("brief", key, body)
    return body


def owner_for(task: str, *, budget: int = BRIEF_BUDGET) -> Owner | None:
    """The skill that owns this change, read before any code is written.

    A turn only reads: it does not write a plan file, because most turns are a question about a
    change rather than the change itself. When the change turns on more than one decision the
    owner carries the plan id the note tells the turn to bind first.
    """
    routed = route(task)
    if routed is None:
        return None
    skills = routed.get("skills") or []
    top = skills[0]
    name = str(top.get("name") or "")
    if not name:
        return None
    checks = tuple(
        Check(
            id=str(check.get("id") or ""),
            summary=str(check.get("summary") or ""),
            command=_runnable(str(check.get("command") or "")),
        )
        for check in (top.get("checks") or [])
    )
    brief_body = brief(name, budget) or {}
    also = tuple(str(other.get("name")) for other in skills[1:4] if other.get("name"))
    plan_path = None
    if len(skills) > 1:
        from architecture import plan as plans

        plan_path = plans.slug(task)
    return Owner(
        skill=name,
        category=str(top.get("category") or ""),
        checks=checks,
        also=also,
        brief=str(brief_body.get("markdown") or ""),
        brief_tokens=int(brief_body.get("tokens") or 0),
        full_tokens=int(brief_body.get("full_tokens") or 0),
        plan=plan_path,
        commands=tuple(
            _runnable(str(command)) for command in (routed.get("commands") or [])
        ),
        ambiguous=routed.get("status") == "ambiguous",
    )


def _runnable(command: str) -> str:
    """The CLI prints ``wa ...``; from a checkout it is ``python scripts/wa ...``."""
    return (
        command.replace("wa ", "python scripts/wa ", 1)
        if command.startswith("wa ")
        else command
    )
