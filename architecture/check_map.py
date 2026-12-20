"""Which deterministic check judges which changed file, and the verdict it returns.

The framework's checks are mostly about *declared architecture*: a migration, an authorization
matrix, a retry budget, a pipeline order. A handful of them also judge a file directly, and those
are the ones that can stand on the change path - a commit cannot be made while one of them fails.

The table below is the whole mapping, in one place, because a mapping spread over call sites is the
thing that rots. A file that no rule names is not checked here; it is still judged by the
repository's own lane (``scripts/check``), which is the blocking lint gate this lane sits beside.

``added_only`` exists for the scanner that reports findings it finds anywhere in a file it is
given: on an added file every line is the change, on a modified file the scanner would fail the
commit for code this branch never touched.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path

from architecture.route import _run


@dataclass(frozen=True)
class Rule:
    """One mapping from changed files to the check that judges them."""

    name: str
    patterns: tuple[str, ...]
    skill: str
    check: str
    added_only: bool = False


_RULES: tuple[Rule, ...] = (
    # A schema change is the one that takes a table offline. It is judged on every SQL file the
    # change adds or edits.
    Rule(
        name="migration",
        patterns=("*.sql", "*/migrations/*", "*/migration/*", "*/alembic/versions/*"),
        skill="schema-migrations",
        check="migration-lint",
    ),
    # The injection scanner reports what it finds in a file it is given, so it judges added files
    # only: a modified file would fail the commit for pre-existing code this branch did not write.
    Rule(
        name="injection",
        patterns=(
            "*.py",
            "*.ts",
            "*.tsx",
            "*.js",
            "*.jsx",
            "*.mjs",
            "*.cjs",
            "*.php",
            "*.rb",
            "*.go",
            "*.java",
            "*.cs",
            "*.sh",
        ),
        skill="injection-defense",
        check="injection-scan",
        added_only=True,
    ),
    Rule(
        name="kubernetes",
        patterns=(
            "k8s/*",
            "*/k8s/*",
            "kube/*",
            "*/kube/*",
            "helm/*",
            "*/helm/*",
            "manifests/*",
            "*/manifests/*",
        ),
        skill="kubernetes-workloads",
        check="k8s-lint",
    ),
    Rule(
        name="plan-contract",
        patterns=(".well-architected/plans/*.yaml",),
        skill="checked-plan",
        check="plan-contract",
    ),
)


@dataclass(frozen=True)
class Match:
    """A rule and the files it applies to."""

    rule: Rule
    paths: tuple[str, ...]


@dataclass(frozen=True)
class Result:
    """What a check said about those files."""

    skill: str
    check: str
    ok: bool
    findings: tuple[str, ...] = ()
    detail: str = ""


def matches(changes: list[tuple[str, str]]) -> list[Match]:
    """Map ``(path, status)`` changes onto the rules that judge them."""
    found: list[Match] = []
    for rule in _RULES:
        selected: list[str] = []
        for path, status in changes:
            if status == "D" or path.endswith("/"):
                continue
            if rule.added_only and status != "A":
                continue
            if any(fnmatch.fnmatch(path, pattern) for pattern in rule.patterns):
                selected.append(path)
        if selected:
            found.append(Match(rule=rule, paths=tuple(dict.fromkeys(selected))))
    return found


def run(
    changes: list[tuple[str, str]], *, root: Path | None = None, timeout: float = 240.0
) -> list[Result]:
    """Run every applicable check; a failing one is the verdict on the change."""
    results: list[Result] = []
    for match in matches(changes):
        body = _run(
            [
                "check",
                "run",
                match.rule.skill,
                match.rule.check,
                "--json",
                "--",
                *match.paths,
            ],
            timeout,
        )
        if body is None:
            results.append(
                Result(
                    skill=match.rule.skill,
                    check=match.rule.check,
                    ok=False,
                    detail="the check could not run (the vendored CLI is not built or the run timed out)",
                )
            )
            continue
        findings = tuple(
            f"{item.get('file', '?')}:{item.get('line', '?')} {item.get('rule', '')} "
            f"{item.get('message', '')}".strip()
            for item in (body.get("findings") or [])
            if str(item.get("severity", "")).upper() in {"FAIL", "ERROR"}
        )
        ok = bool(body.get("ok", not findings)) and not findings
        results.append(
            Result(
                skill=match.rule.skill,
                check=match.rule.check,
                ok=ok,
                findings=findings,
                detail=""
                if ok
                else f"{len(findings)} finding(s) in {', '.join(match.paths)}",
            )
        )
    return results


def report(results: list[Result]) -> str:
    """A lane's output: one line per check, every finding under the check that made it."""
    if not results:
        return "no framework check applies to the changed files"
    lines: list[str] = []
    for result in results:
        state = "ok" if result.ok else "failed"
        lines.append(
            f"{result.skill}/{result.check}: {state}"
            + (f" - {result.detail}" if result.detail else "")
        )
        lines.extend(f"  {finding}" for finding in result.findings)
    return "\n".join(lines)


def changed_files(changes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Normalize a git name-status listing into ``(path, status)`` pairs."""
    return [(path, (status or "M")[0].upper()) for path, status in changes if path]


__all__ = ["Match", "Result", "Rule", "changed_files", "matches", "report", "run"]
