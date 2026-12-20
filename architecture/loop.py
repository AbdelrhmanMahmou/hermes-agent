"""A finding in, a green gate out: the loop that closes without a person in it.

The framework already names the skill that owns a change and ships the check that judges it. What
was missing is the part between: take a finding the lane already produced, read the rule, apply the
change, re-run the check, and stop in one of three states - a green gate, an escalation carrying
the check's own output, or a refusal because the finding does not say enough to act on. Never "it
is probably fine".

No step here is a model call. The rule is read from the framework (``architecture.route``), the
change comes from a repair the rule prescribes (``architecture.repairs``), and the verdict comes
from the check, so the loop cannot spend tokens re-deriving what is written down. A rule with no
repair is refused rather than handed to a model to improvise.

Outside the loop on purpose: pushing, deleting, spending and contacting anyone. The loop commits on
the branch it is on and never leaves it; ``guard`` refuses a protected branch, and nothing here
runs a push.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from architecture import findings, gate, repairs, route
from architecture.findings import Finding
from architecture.route import REPO

GREEN = "green"
ESCALATED = "escalated"
REFUSED = "refused"

MAX_ATTEMPTS = 3
PROTECTED_BRANCHES = frozenset({"main", "master", "HEAD"})

# ``wa check run <skill> <check> -- <usage>``, however the launcher is spelled in the usage line.
_CHECK_RUN = re.compile(r"check\s+run\s+(\S+)\s+(\S+)\s+--\s+(.*)$")

# The tokens a shipped check's usage line uses for "the file under change".
_PATH_TOKENS = frozenset({"PATH", "PATH...", "PATHS", "FILE", "FILE..."})


class Guard(RuntimeError):
    """An action the loop is not allowed to take, whatever the finding says."""


@dataclass(frozen=True)
class Step:
    """One attempt: what the repair did, and whether the check accepted it."""

    number: int
    summary: str
    ok: bool
    detail: str = ""


@dataclass(frozen=True)
class Outcome:
    """How the loop ended. One of three states, always with the evidence behind it."""

    state: str
    finding: Finding
    skill: str = ""
    rule: str = ""
    steps: tuple[Step, ...] = ()
    gate: str = ""
    commit: str = ""
    question: str = ""
    reason: str = ""
    evidence: str = ""
    model_calls: int = 0

    def report(self) -> str:
        """The shape asked for: what was flagged, what the rule required, what the gate says now."""
        head = f"loop: {self.state} - {len(self.steps)} attempt(s), {self.model_calls} model calls"
        lines = [head]
        if self.state == REFUSED:
            lines.append(f"refused  {self.reason}")
            return "\n".join(lines)
        lines.append(
            f"finding  {self.finding.path}:{self.finding.line}  {self.finding.rule}"
            f"  {self.finding.detail}"
        )
        if self.rule:
            lines.append(f"rule     {self.rule}")
        for step in self.steps:
            state = "ok" if step.ok else "failed"
            lines.append(f"attempt {step.number}  {step.summary}  ->  {state}")
            lines.extend(
                f"         {line}" for line in step.detail.splitlines() if line
            )
        if self.question:
            lines.append(f"question {self.question}")
            lines.append("recommend no")
        if self.gate:
            lines.append(f"gate     {self.gate}")
        if self.commit:
            lines.append(f"commit   {self.commit}")
        return "\n".join(lines)


def run(
    finding: Finding,
    *,
    root: Path = REPO,
    base: str = "",
    repair: repairs.Repair | None = None,
    judge=None,
    gate_run=None,
    commit: bool = True,
    attempts: int = MAX_ATTEMPTS,
    baseline: tuple[Finding, ...] = (),
) -> Outcome:
    """Take one finding as far as it goes, and stop in a state that says which way it went."""
    gap = finding.missing()
    if gap:
        return Outcome(REFUSED, finding, reason=gap)
    base = base or finding.base
    owner = _owner(finding.task(), finding.path)
    if owner is None:
        return Outcome(
            REFUSED,
            finding,
            reason="the router named no skill for this finding (the vendored CLI is not"
            " built, or nothing matched)",
        )
    repair = repair or repairs.repair_for(finding.rule)
    if repair is None:
        return Outcome(
            REFUSED,
            finding,
            skill=owner.skill,
            reason=f"no repair is registered for {finding.rule}: the loop does not write"
            " code it has no rule for",
        )
    judge = judge or _judge
    before = {(item.rule, item.path) for item in baseline} or {
        (finding.rule, finding.path)
    }
    gate_run = gate_run or _gate
    steps: list[Step] = []
    feedback: str | None = None
    applied = repairs.Applied(False)
    accepted = False
    for number in range(1, attempts + 1):
        applied = repair.apply(finding, root, feedback)
        if not applied.changed:
            steps.append(
                Step(number, applied.summary or "no change", False, applied.detail)
            )
            break
        accepted, detail = judge(finding, owner, root, before)
        steps.append(Step(number, applied.summary, accepted, detail))
        if accepted:
            break
        feedback = detail
    if not accepted:
        return _escalate(finding, owner, steps, applied)
    passed, gate_detail = gate_run(root, base)
    if not passed:
        return Outcome(
            ESCALATED,
            finding,
            skill=owner.skill,
            rule=_requirement(owner, finding),
            steps=tuple(steps),
            gate=gate_detail,
            question=f"commit {finding.path} with a red gate? yes or no",
            evidence=gate_detail,
        )
    sha = ""
    if commit:
        try:
            sha = _commit(root, finding, applied, steps, owner)
        except Guard as exc:
            return Outcome(
                REFUSED,
                finding,
                skill=owner.skill,
                rule=_requirement(owner, finding),
                steps=tuple(steps),
                gate=gate_detail,
                reason=str(exc),
            )
    return Outcome(
        GREEN,
        finding,
        skill=owner.skill,
        rule=_requirement(owner, finding),
        steps=tuple(steps),
        gate=gate_detail,
        commit=sha,
        evidence=steps[-1].detail if steps else "",
    )


def _requirement(owner: route.Owner, finding: Finding) -> str:
    """The rule in one line: which skill owns the change, and what it says the fix is."""
    return f"{owner.skill}: {finding.remedy}"


def _escalate(
    finding: Finding, owner: route.Owner, steps: list[Step], applied: repairs.Applied
) -> Outcome:
    """The check would not pass: hand back its output and one question that takes one word."""
    evidence = steps[-1].detail if steps else applied.detail
    return Outcome(
        ESCALATED,
        finding,
        skill=owner.skill,
        rule=_requirement(owner, finding),
        steps=tuple(steps),
        question=f"keep {finding.path}:{finding.line} as it is? yes or no",
        evidence=evidence,
    )


def _judge(
    finding: Finding,
    owner: route.Owner,
    root: Path,
    before: set[tuple[str, str]],
) -> tuple[bool, str]:
    """The verdict: the lane that produced the finding, then the check the owning skill ships.

    Every blocking finding on the file counts, not only the rule being fixed: a repair that
    trades one violation for another has closed nothing.
    """
    lines: list[str] = []
    ok = True
    try:
        again = findings.from_lane(root=root, base=finding.base, path=finding.path)
    except findings.LaneError as exc:
        return False, f"lane: could not be read: {exc}"
    same = [item for item in again if item.rule == finding.rule]
    if same:
        ok = False
        lines.append(
            "lane: "
            + "; ".join(f"{item.path}:{item.line} {item.rule}" for item in same)
        )
    else:
        lines.append("lane: clean")
    argv = check_argv(owner, finding.path)
    if argv is None:
        lines.append(
            f"check {owner.skill}: ships no check this loop can run mechanically"
        )
        return ok, "\n".join(lines)
    done = subprocess.run(
        argv,
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=300.0,
        check=False,
    )
    passed = done.returncode == 0
    ok = ok and passed
    lines.append(f"check {owner.skill}: {'ok' if passed else 'failed'}")
    if not passed:
        lines.extend((done.stdout + done.stderr).strip().splitlines()[-10:])
    return ok, "\n".join(lines)


def _owner(task: str, path: str) -> route.Owner | None:
    """The router's ranked skills, first whose check the loop can run; its top match when none can.

    The router ranks by meaning, and its top match can be a skill that ships no check this loop can
    run. The rank below it is still the framework's answer, so the loop walks the ranks it was
    given instead of inventing a skill of its own.
    """
    top = route.owner_for(task)
    if top is None or check_argv(top, path) is not None:
        return top
    for entry in ((route.route(task) or {}).get("skills") or [])[1:4]:
        if str(entry.get("name") or "") not in top.also:
            continue
        candidate = _owner_entry(entry)
        if candidate is not None and check_argv(candidate, path) is not None:
            return candidate
    return top


def _owner_entry(entry: dict) -> route.Owner | None:
    """One routed skill as an Owner, the same shape ``owner_for`` returns for the top match."""
    name = str(entry.get("name") or "")
    if not name:
        return None
    brief = route.brief(name) or {}
    return route.Owner(
        skill=name,
        category=str(entry.get("category") or ""),
        checks=tuple(
            route.Check(
                id=str(check.get("id") or ""),
                summary=str(check.get("summary") or ""),
                command=route._runnable(str(check.get("command") or "")),
            )
            for check in (entry.get("checks") or [])
        ),
        brief=str(brief.get("markdown") or ""),
    )


def check_argv(owner: route.Owner, path: str) -> list[str] | None:
    """A shipped check as a runnable command, or None when its usage cannot be filled mechanically."""
    for check in owner.checks:
        argv = _argv(check.command, path, owner.skill)
        if argv is not None:
            return argv
    return None


def _argv(command: str, path: str, skill: str) -> list[str] | None:
    """A shipped check as a command this loop can run, or None when its usage cannot be filled."""
    match = _CHECK_RUN.search(command)
    if match:
        name, check, usage = match.groups()
        filled = _fill(usage, path)
        if filled is None:
            return None
        return [
            sys.executable,
            str(route.wa_script()),
            "check",
            "run",
            name,
            check,
            "--",
            *filled,
        ]
    optional = re.findall(r"\[[^\]]*\]", command)
    required = re.sub(r"\[[^\]]*\]", " ", command).split()
    if len(required) < 3 or not required[1].endswith(".py"):
        return None
    script = _skill_script(skill, Path(required[1]).name)
    if script is None:
        return None
    argv = [sys.executable, str(script)]
    filled = False
    for token in required[2:]:
        if token in _PATH_TOKENS:
            argv.append(path)
            filled = True
        else:
            argv.append(token)
    if not filled:
        return None
    if any("--json" in group for group in optional) or "--json" in required:
        argv.append("--json")
    return argv


def _fill(usage: str, path: str) -> list[str] | None:
    """The usage alternative that names the file, with the path in place and ``--json`` if offered."""
    for alternative in usage.split("|"):
        optional = re.findall(r"\[[^\]]*\]", alternative)
        required = re.sub(r"\[[^\]]*\]", " ", alternative).split()
        if not any(token in _PATH_TOKENS for token in required):
            continue
        argv = [path if token in _PATH_TOKENS else token for token in required]
        if any("--json" in group for group in optional):
            argv.append("--json")
        return argv
    return None


def _skill_script(skill: str, name: str) -> Path | None:
    """The check script that ships beside its skill: the usage line's path is relative to it."""
    for candidate in sorted(
        (REPO / "vendor" / "well-architected" / "skills").glob(
            f"*/{skill}/scripts/{name}"
        )
    ):
        return candidate
    return None


def _gate(root: Path, base: str) -> tuple[bool, str]:
    """The repository gate. A gate that did not run is not a green gate."""
    verdict = gate.check(mode="branch", base=base or None)
    if not verdict.ran:
        return False, f"did not run: {verdict.detail}"
    if not verdict.ok:
        return False, "failed\n" + verdict.detail
    return True, f"ok (branch, base {base or 'origin/main'})"


def guard(branch: str) -> None:
    """Refuse the branches the loop must never commit on."""
    if branch in PROTECTED_BRANCHES:
        raise Guard(f"refusing to commit on {branch}: the loop works on its own branch")


def _commit(
    root: Path,
    finding: Finding,
    applied: repairs.Applied,
    steps: list[Step],
    owner: route.Owner,
) -> str:
    """Commit what the repair changed, on the branch already checked out. Never a push."""
    guard(_git(root, "rev-parse", "--abbrev-ref", "HEAD").strip())
    _git(root, "add", "--", *applied.paths)
    _git(
        root,
        "commit",
        "-m",
        _message(finding, applied, steps, owner),
        "--",
        *applied.paths,
    )
    return _git(root, "rev-parse", "--short", "HEAD").strip()


def _message(
    finding: Finding, applied: repairs.Applied, steps: list[Step], owner: route.Owner
) -> str:
    subject = f"fix({_scope(finding.path)}): {applied.summary}"
    body = (
        f"Code health flagged {finding.rule} at {finding.path}:{finding.line}"
        f" ({finding.detail}). The rule that owns it, {owner.skill}, requires:"
        f" {finding.remedy}\n\n"
        f"The loop applied the repair and re-ran the check: {steps[-1].detail.splitlines()[0]}"
        " and the gate.\n\n[skip ci]"
    )
    return f"{subject}\n\n{body}"


def _scope(path: str) -> str:
    """The area a path belongs to, for a conventional-commit scope."""
    parts = path.split("/")
    return parts[0] if len(parts) > 1 else Path(path).stem


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=120.0,
        check=False,
    )
    if done.returncode != 0:
        raise Guard(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def main(argv: list[str] | None = None) -> int:
    """``python -m architecture.loop``: one finding from the lane, taken to a state."""
    parser = argparse.ArgumentParser(
        prog="python -m architecture.loop", description=__doc__
    )
    parser.add_argument(
        "--base", default="origin/main", help="base revision the lane judges against"
    )
    parser.add_argument("--file", default="", help="the file whose finding to take")
    parser.add_argument("--rule", default="", help="the rule whose finding to take")
    parser.add_argument("--attempts", type=int, default=MAX_ATTEMPTS)
    parser.add_argument(
        "--no-commit", action="store_true", help="stop before the commit"
    )
    parser.add_argument("--json", action="store_true", help="the outcome as JSON")
    args = parser.parse_args(argv)
    try:
        found = findings.from_lane(
            root=REPO, base=args.base, rule=args.rule, path=args.file
        )
    except findings.LaneError as exc:
        print(f"loop: refused - the lane could not be read: {exc}", file=sys.stderr)
        return 2
    if not found:
        print("loop: nothing to do - the lane reports no finding for that selection")
        return 0
    outcome = run(
        found[0],
        root=REPO,
        base=args.base,
        commit=not args.no_commit,
        attempts=args.attempts,
        baseline=found,
    )
    if args.json:
        print(json.dumps(asdict(outcome), indent=1, ensure_ascii=False, default=str))
    else:
        print(outcome.report())
    return {GREEN: 0, ESCALATED: 1, REFUSED: 2}[outcome.state]


if __name__ == "__main__":
    raise SystemExit(main())
