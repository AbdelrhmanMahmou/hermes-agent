"""Per-person memory: one bounded, file-backed store for each person the bot talks to.

The built-in `memory` tool keeps one MEMORY.md and one USER.md per profile, which is right for one
user and wrong for a bot that answers many: every person's facts would share one file and one
budget, and one person's note would enter another person's prompt. This is the storage half of a
per-person surface - a file per person, the same § delimiter, the same strict injection screen and
the same atomic write as the profile store, with the budget counted per person - so a restart finds
exactly what was there, and nobody reads anyone else's.

The model-facing tool that sits on top of this is the next slice: it is a new core tool, which also
means the prompt-surface snapshot and its approval, and that is not this change.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home
from tools.memory_tool_store import ENTRY_DELIMITER, MemoryStore, _scan_memory_content
from utils import atomic_write_text

DEFAULT_CHAR_LIMIT = 2200
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def people_dir() -> Path:
    """Where the per-person stores live, resolved per call (HERMES_HOME may switch after import)."""
    return get_hermes_home() / "memories" / "people"


def key_for(platform: str, chat_id: object) -> str:
    """The store key for one person: stable across restarts and safe as a file name."""
    raw = f"{str(platform or 'unknown').strip().lower()}-{str(chat_id or 'unknown').strip()}"
    return _UNSAFE.sub("-", raw).strip("-")[:120] or "unknown"


class PersonMemory:
    """One person's entries: load, add, forget, and a budget of their own."""

    def __init__(
        self, key: str, limit: int = DEFAULT_CHAR_LIMIT, directory: Path | None = None
    ) -> None:
        self.key = key
        self.limit = int(limit)
        self.path = Path(directory or people_dir()) / f"{key}.md"
        self.entries: list[str] = []
        self.load()

    def load(self) -> list[str]:
        """Read the file as it is now; a missing file is an empty memory, not an error."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            self.entries = []
            return self.entries
        self.entries = [
            part.strip() for part in text.split(ENTRY_DELIMITER) if part.strip()
        ]
        return self.entries

    def text(self) -> str:
        """What a prompt would carry for this person."""
        return ENTRY_DELIMITER.join(self.entries)

    def used(self) -> int:
        return len(self.text())

    def _lock(self):
        """The profile store's portable lock, on this person's file.

        A read-modify-write without it loses a concurrent write: two workers (a turn and a
        subagent, two chats) each load the file, each append, and the second save erases the
        first. The lock is taken on a separate .lock file so the store itself can still be
        atomically replaced, and the file is re-read inside it.
        """
        return MemoryStore._file_lock(self.path)

    def add(self, text: str) -> dict[str, Any]:
        """Add one entry, unless it is empty, poisoned, already there, or would break the budget."""
        with self._lock():
            self.load()
            return self._add(text)

    def _add(self, text: str) -> dict[str, Any]:
        entry = " ".join(str(text or "").split())
        if not entry:
            return {"success": False, "error": "the entry is empty"}
        problem = _scan_memory_content(entry)
        if problem:
            return {"success": False, "error": problem}
        if entry in self.entries:
            return {"success": True, "unchanged": True, "count": len(self.entries)}
        grown = ENTRY_DELIMITER.join([*self.entries, entry])
        if len(grown) > self.limit:
            return {
                "success": False,
                "error": f"this would put {len(grown)} chars into a {self.limit}-char budget; forget something first",
                "used": self.used(),
            }
        self.entries.append(entry)
        self.save()
        return {"success": True, "count": len(self.entries)}

    def forget(self, text: str) -> dict[str, Any]:
        """Drop the entry that starts with *text*; the first match wins, as the profile store does."""
        with self._lock():
            self.load()
            return self._forget(text)

    def _forget(self, text: str) -> dict[str, Any]:
        wanted = " ".join(str(text or "").split())
        for index, entry in enumerate(self.entries):
            if entry == wanted or entry.startswith(wanted):
                del self.entries[index]
                self.save()
                return {"success": True, "removed": entry, "count": len(self.entries)}
        return {
            "success": False,
            "error": f"nothing in {self.key}'s memory starts with that",
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, self.text())
