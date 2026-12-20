"""One person, however many platforms they write from.

The same person on Telegram and on WhatsApp is one person with one set of grants. Sharing names a
PERSON, not a handle: the owner links a name to the handles he knows, and a grant to that name then
works from any of them. A handle nobody linked is its own person, so an unlinked stranger gains
nothing from a link that does not name them.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

FILE_NAME = "people.json"
_SLUG = re.compile(r"[^a-z0-9\u0600-\u06ff]+")


def person_slug(name: str) -> str:
    """A stable person id from the name the owner typed (Arabic kept as it is)."""
    out = _SLUG.sub("-", str(name or "").strip().lower()).strip("-")
    return out or ""


def handle_key(platform: str, user_id: str) -> str:
    """One handle as it is stored: ``platform:id``."""
    name = str(platform or "").split(".")[-1].lower()
    return f"{name}:{user_id or ''}"


class PeopleRegistry:
    """The owner's people and their handles, kept beside his own space."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        people = data.get("people") if isinstance(data, dict) else None
        return people if isinstance(people, dict) else {}

    def _save(self, people: dict[str, dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"people": people}, ensure_ascii=False, indent=1,
                                        sort_keys=True), encoding="utf-8")

    def people(self) -> dict[str, dict]:
        return self._load()

    def person_for(self, platform: str, user_id: str) -> Optional[str]:
        """The person this handle belongs to, or None when it was never linked."""
        wanted = handle_key(platform, user_id)
        for person, record in self._load().items():
            if wanted in (record.get("handles") or []):
                return person
        return None

    def handles_for(self, person: str) -> list[str]:
        return list((self._load().get(person) or {}).get("handles") or [])

    def resolve(self, text: str) -> Optional[str]:
        """A person id from the name the owner used, or from one of their handles."""
        wanted = person_slug(text) or str(text or "").strip().lower()
        people = self._load()
        if wanted in people:
            return wanted
        if ":" in str(text or ""):
            platform, _, user_id = str(text).partition(":")
            return self.person_for(platform, user_id)
        return None

    def link(self, person: str, handles: Iterable[str]) -> dict:
        """Add handles to a person, creating them when needed. One handle, one person."""
        pid = person_slug(person) or str(person or "").strip().lower()
        if not pid:
            raise ValueError("a person needs a name")
        people = self._load()
        for other, record in people.items():
            if other == pid:
                continue
            record["handles"] = [h for h in (record.get("handles") or []) if h not in set(handles)]
        record = people.setdefault(pid, {"name": str(person).strip(), "handles": []})
        merged = list(dict.fromkeys([*(record.get("handles") or []), *handles]))
        record["handles"] = merged
        people[pid] = record
        self._save({k: v for k, v in people.items() if v.get("handles")})
        return record

    def unlink(self, person: str, handle: str) -> bool:
        pid = self.resolve(person) or person_slug(person)
        people = self._load()
        record = people.get(pid)
        if not record or handle not in (record.get("handles") or []):
            return False
        record["handles"] = [h for h in record["handles"] if h != handle]
        if record["handles"]:
            people[pid] = record
        else:
            people.pop(pid, None)
        self._save(people)
        return True


def canonical_viewer(platform: str, user_id: str, registry: Optional[PeopleRegistry]) -> str:
    """The id a grant is checked against: the person when the handle is linked, else the handle.

    This is what makes one person one identity across platforms: the grant names the person, and
    either handle resolves to them.
    """
    if registry is not None:
        person = registry.person_for(platform, user_id)
        if person:
            return person
    return str(user_id or "")
