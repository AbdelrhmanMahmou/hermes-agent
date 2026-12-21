"""``person_memory``: what the bot remembers about the person it is talking to, and nobody else.

One store per person (``tools/memory_people.py``), keyed by the sender the gateway resolved for this
turn - never by a name the model supplies, so a turn cannot read or write someone else's memory.
Three actions: add, forget, list. The store is a file on disk, so a restart finds it exactly as it
was.
"""

from __future__ import annotations

import json
from typing import Any

from gateway.user_scope import scope_from_env
from tools.memory_people import PersonMemory, key_for
from tools.registry import registry, tool_error

ACTIONS = ("add", "forget", "list")


def _key() -> str:
    scope = scope_from_env()
    return key_for(scope.identity.platform, scope.identity.user_id)


def person_memory_tool(action: str = "list", entry: str = "") -> str:
    """Run one action against the caller's own memory."""
    if action not in ACTIONS:
        return tool_error(f"unknown action {action!r}; use one of {', '.join(ACTIONS)}")
    memory = PersonMemory(_key())
    if action == "list":
        return json.dumps(
            {
                "success": True,
                "count": len(memory.entries),
                "used": memory.used(),
                "limit": memory.limit,
                "entries": memory.entries,
            },
            ensure_ascii=False,
        )
    if not entry.strip():
        return tool_error(f"{action} needs the entry text")
    result = memory.add(entry) if action == "add" else memory.forget(entry)
    return json.dumps(result, ensure_ascii=False)


PERSON_MEMORY_SCHEMA: dict[str, Any] = {
    "name": "person_memory",
    "description": """What this bot remembers about the person it is talking to - their own store,
separate from everyone else's and from the agent's own notes.

'add' keeps one durable fact about them ("prefers Arabic", "ships on Fridays"); it is theirs, so
record what they said about themselves or what they asked you to remember, not guesses. 'forget'
drops the entry that starts with the text given. 'list' shows what is held, how much of their budget
it uses, and the limit. A fact already held is not written twice, and an entry that would break the
budget is refused instead of truncating what is there.""",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "entry": {
                "type": "string",
                "description": "add/forget: the fact, or the start of the one to drop.",
            },
        },
        "required": ["action"],
    },
}

registry.register(
    name="person_memory",
    toolset="person_memory",
    schema=PERSON_MEMORY_SCHEMA,
    handler=lambda args, **kw: person_memory_tool(**args),
    description="What the bot remembers about this person alone, kept in their own store.",
    emoji="🧠",
)
