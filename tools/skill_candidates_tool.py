"""``skill_candidates``: the work that repeats, read from the session store rather than from memory.

The detector (``tools/skill_candidates.py``) counts sequences of tool calls. This is what feeds it:
the transcripts of the most recent sessions, turned into one ``Step`` per user turn. Nothing here
calls a model and nothing here writes a skill - a candidate is the argument for writing one, and the
writing stays on the ``/learn`` + ``skill_manage`` path with its authoring standards and security
scan.
"""

from __future__ import annotations

import json
from contextlib import ExitStack
from typing import Any, Optional

from hermes_constants import get_hermes_home
from persistence.conversation.messages import TranscriptRead
from persistence.conversation.sessions import RecentBrowseQuery
from persistence_assembly import open_persistence_reader
from tools.registry import registry, tool_error
from tools.skill_candidates import DEFAULT_MIN_COUNT, Step, find_candidates

DEFAULT_SESSIONS = 10
DEFAULT_LIMIT = 5
DEFAULT_MAX_WINDOW = 3
# A transcript read is capped: the detector only needs the shape of the work, and a 400K-message
# store must not be walked to answer a question about repetition.
MAX_MESSAGES_PER_SESSION = 400
_REQUEST_CHARS = 200
# Subagent, cron and tool-driven sessions are not the user's own work, so they are not evidence of
# what the user repeats.
_HIDDEN_SESSION_SOURCES = ("kanban", "subagent", "tool")


def _text(content: Any) -> str:
    """The text of a message body, whether it is a string or a list of blocks."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(str(block.get("text") or ""))
            elif isinstance(block, str):
                parts.append(block)
        return " ".join(parts).strip()
    return "" if content is None else str(content).strip()


def _call_name(call: Any) -> str:
    """The tool name out of one tool_calls entry, whichever shape the store kept."""
    if isinstance(call, dict):
        function = call.get("function")
        if isinstance(function, dict):
            return str(function.get("name") or "").strip()
        return str(call.get("name") or "").strip()
    function = getattr(call, "function", None)
    if isinstance(function, dict):
        return str(function.get("name") or "").strip()
    return str(getattr(function, "name", "") or getattr(call, "name", "") or "").strip()


def steps_from_rows(rows: Any) -> list[Step]:
    """One step per user turn: the request, and the tools that turn called, in order."""
    steps: list[Step] = []
    request = ""
    tools: list[str] = []
    fallback_tools: list[str] = []
    for row in rows:
        role = str(getattr(row, "role", "") or "")
        if role == "user":
            if request or tools:
                steps.append(Step(request=request[:_REQUEST_CHARS], tools=tuple(tools)))
            request, tools = _text(getattr(row, "content", "")), []
        elif role == "assistant":
            for call in getattr(row, "tool_calls", ()) or ():
                name = _call_name(call)
                if name:
                    tools.append(name)
        elif role == "tool":
            name = str(getattr(row, "tool_name", "") or "").strip()
            if name:
                fallback_tools.append(name)
    if request or tools:
        steps.append(Step(request=request[:_REQUEST_CHARS], tools=tuple(tools)))
    if not any(step.tools for step in steps) and fallback_tools:
        # A store that keeps tool results but not the calls: the results are the same sequence.
        steps = [Step(request=steps[-1].request if steps else "", tools=tuple(fallback_tools))]
    return steps


def _recent_session_ids(persistence: Any, limit: int) -> list[str]:
    """The most recent sessions the user drove themselves, newest first."""
    sessions = persistence.sessions.list_recent_sessions(
        RecentBrowseQuery(
            limit=limit + 10,
            exclude_sources=_HIDDEN_SESSION_SOURCES,
            timeout_seconds=3.0,
        )
    )
    return [str(session.session_id) for session in sessions][:limit]


def _read_steps(session_ids: list[str], *, reader: Optional[Any] = None) -> tuple[list[Step], int]:
    """Steps across the given sessions, and how many were actually read."""
    if reader is not None:
        persistence = reader
        handles = None
    else:
        handles = ExitStack()
        persistence = handles.enter_context(open_persistence_reader(get_hermes_home()))
        persistence.ready()
    try:
        steps: list[Step] = []
        read = 0
        for session_id in session_ids:
            # Bounded read: a long session can hold hundreds of thousands of rows, and the detector
            # only needs the newest turns. Reading the whole transcript to keep the last 400 built
            # the whole thing in memory first, which is the cost this avoids.
            rows = persistence.messages.read_transcript(
                session_id, TranscriptRead(latest=True, limit=MAX_MESSAGES_PER_SESSION)
            )
            if not rows:
                continue
            read += 1
            steps.extend(steps_from_rows(rows))
        return steps, read
    finally:
        if handles is not None:
            handles.close()


def skill_candidates_tool(
    limit: int = DEFAULT_LIMIT,
    sessions: int = DEFAULT_SESSIONS,
    min_count: int = DEFAULT_MIN_COUNT,
    session_id: str = "",
) -> str:
    """Report the sequences of work that repeat, with how often and the last time."""
    if limit < 1:
        return tool_error("limit must be at least 1")
    if sessions < 1:
        return tool_error("sessions must be at least 1")
    try:
        session_ids = [session_id] if session_id else None
        if session_ids is None:
            # One reader for the listing and the reads: two SQLite readers on the same file for one
            # answer is a connection and a lock held for nothing.
            with open_persistence_reader(get_hermes_home()) as persistence:
                persistence.ready()
                session_ids = _recent_session_ids(persistence, sessions)
                steps, read = _read_steps(session_ids, reader=persistence)
        else:
            steps, read = _read_steps(session_ids)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        return tool_error(f"could not read the session store: {exc}", success=False)
    found = find_candidates(steps, min_count=min_count, max_window=DEFAULT_MAX_WINDOW)
    return json.dumps(
        {
            "success": True,
            "sessions_read": read,
            "turns": len(steps),
            "count": len(found),
            "candidates": [
                {
                    "name": candidate.name,
                    "tools": list(candidate.tools),
                    "count": candidate.count,
                    "last_request": candidate.request,
                    "why": (
                        f"ran {candidate.count} times; the last one was asked as "
                        f"\u201c{candidate.request}\u201d"
                    ),
                    "next": "write it with /learn, or with skill_manage, following the authoring standards",
                }
                for candidate in found[:limit]
            ],
        },
        ensure_ascii=False,
    )


SKILL_CANDIDATES_SCHEMA: dict[str, Any] = {
    "name": "skill_candidates",
    "description": """The work that repeats in this person's recent sessions, as candidates for a
skill. Read from the stored transcripts, not from memory: it counts sequences of tool calls and
reports the ones that ran at least a few times, with how often and the request that last produced
one.

It does not write a skill and does not change anything - a candidate is the argument for writing one.
When a candidate is worth it, write the skill with /learn or skill_manage so it goes through the
authoring standards and the security scan. Report a candidate to the person with its count and its
last request, so they can decide quickly.""",
    "parameters": {
        "type": "object",
        "properties": {
            "limit": {"type": "integer", "description": "How many candidates to report (default 5)."},
            "sessions": {
                "type": "integer",
                "description": "How many recent sessions to read (default 10).",
            },
            "min_count": {
                "type": "integer",
                "description": "How often a sequence must repeat to count as a candidate (default 3).",
            },
            "session_id": {
                "type": "string",
                "description": "Read one session instead of the recent ones.",
            },
        },
        "required": [],
    },
}

registry.register(
    name="skill_candidates",
    toolset="skill_candidates",
    schema=SKILL_CANDIDATES_SCHEMA,
    handler=lambda args, **kw: skill_candidates_tool(**args),
    description="Work that repeats in recent sessions, as candidates for a skill.",
    emoji="🔁",
)
