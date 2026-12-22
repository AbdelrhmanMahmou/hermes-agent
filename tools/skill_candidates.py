"""Repeated work, found without a model call: the sequences worth turning into a skill.

``/learn`` authors a skill when someone asks for one. This is the other half: it reads the work that
already happened and reports what repeats, so the asking can be prompted by evidence instead of by
memory. Nothing here calls a model - a sequence of tool calls is a string, and counting strings is
cheap, which is the whole point of doing it before any skill gets written.

A candidate is not a skill. It is the argument for writing one: this sequence ran N times, here is
the most recent request that produced it, and here is a name to start from.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

DEFAULT_MIN_COUNT = 3
DEFAULT_MAX_WINDOW = 3

_SLUG_STRIP = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Step:
    """One turn of work: what was asked, and the tools it took, in order."""

    request: str
    tools: tuple[str, ...]


@dataclass(frozen=True)
class Candidate:
    """A sequence of work that repeats: the argument for a skill, with where it was seen."""

    tools: tuple[str, ...]
    count: int
    first_index: int
    last_index: int
    request: str

    @property
    def name(self) -> str:
        """A starting name for the skill, from the tools it uses."""
        return suggest_name(self.tools)

    @property
    def weight(self) -> int:
        """How much work the repetition is worth: length times count."""
        return len(self.tools) * self.count


def _clean(tool: object) -> str:
    """One tool name, without arguments or case: ``Browser(click)`` is ``browser``."""
    name = str(tool or "").strip().lower()
    for cut in ("(", ":", " "):
        name = name.split(cut, 1)[0]
    return name


def signature(tools: Sequence[object]) -> tuple[str, ...]:
    """The stable key of a sequence: the tool names, cleaned, with the empty ones dropped."""
    return tuple(name for name in (_clean(tool) for tool in tools) if name)


def suggest_name(tools: Sequence[str]) -> str:
    """A slug to start a skill name from: ``browser -> read -> write`` is ``browser-read-write``."""
    seen: list[str] = []
    for tool in signature(tools):
        if not seen or seen[-1] != tool:
            seen.append(tool)
    slug = _SLUG_STRIP.sub("-", "-".join(seen)).strip("-")
    return slug or "workflow"


def _windows(steps: Sequence[Step], size: int) -> Iterable[tuple[int, tuple[str, ...]]]:
    """Every run of ``size`` consecutive steps that used a tool, as (start index, tools)."""
    for start in range(len(steps) - size + 1):
        chunk = steps[start:start + size]
        if any(not step.tools for step in chunk):
            continue
        yield start, tuple(tool for step in chunk for tool in signature(step.tools))


def find_candidates(
    steps: Sequence[Step],
    *,
    min_count: int = DEFAULT_MIN_COUNT,
    max_window: int = DEFAULT_MAX_WINDOW,
) -> list[Candidate]:
    """The sequences that ran at least ``min_count`` times, longest and most frequent first.

    A longer sequence that repeats as often as a shorter one it contains wins: the skill worth
    writing is the whole workflow, not one step of it.
    """
    if min_count < 2 or not steps:
        return []
    found: dict[tuple[str, ...], Candidate] = {}
    for size in range(1, max(1, max_window) + 1):
        seen: dict[tuple[str, ...], list[int]] = {}
        for start, tools in _windows(steps, size):
            seen.setdefault(tools, []).append(start)
        for tools, starts in seen.items():
            if len(starts) < min_count:
                continue
            found[tools] = Candidate(
                tools=tools,
                count=len(starts),
                first_index=starts[0],
                last_index=starts[-1],
                request=steps[starts[-1]].request,
            )
    kept: list[Candidate] = []
    for candidate in sorted(found.values(), key=lambda c: (c.weight, len(c.tools)), reverse=True):
        if any(_contains(other.tools, candidate.tools) for other in kept):
            continue
        kept.append(candidate)
    return kept


def _contains(outer: tuple[str, ...], inner: tuple[str, ...]) -> bool:
    """Whether ``inner`` appears as a contiguous run inside ``outer``."""
    if len(inner) > len(outer):
        return False
    return any(outer[i:i + len(inner)] == inner for i in range(len(outer) - len(inner) + 1))


def describe(candidate: Candidate) -> str:
    """One line a person can judge: what repeats, how often, and what asked for it."""
    steps = " -> ".join(candidate.tools)
    return f"{steps} x{candidate.count} (last: {candidate.request.strip()[:80]})"
