"""Private by default, with per-item sharing at the granularity of a person or a group.

A record is invisible to everyone but its owner until the owner marks it shareable. A share names
who may see it: anyone, specific people, or a specific group. A group share is not a personal one -
someone who merely shares a group with the owner sees a group-shared item only inside that group.
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

ANYONE, PEOPLE, GROUP, PRIVATE = "anyone", "people", "group", "private"


@dataclass(frozen=True)
class ShareRule:
    """Who may see one record, as the owner set it."""

    scope: str = PRIVATE
    people: frozenset[str] = field(default_factory=frozenset)
    groups: frozenset[str] = field(default_factory=frozenset)

    def allows(self, viewer_id: str, *, group_id: Optional[str] = None) -> bool:
        if self.scope == ANYONE:
            return True
        if self.scope == PEOPLE:
            return viewer_id in self.people
        if self.scope == GROUP:
            # Only inside that group: sharing a group is not a personal permission.
            return bool(group_id) and group_id in self.groups
        return False


def may_disclose(rule: ShareRule, viewer_id: str, *, group_id: Optional[str] = None) -> bool:
    """Whether ``viewer_id`` may be told this record, here (``group_id`` when asking in a group)."""
    return rule.allows(viewer_id, group_id=group_id)


class SharingStore:
    """One owner's share rules, kept beside their own space as a small JSON file."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.path = self.root / "sharing.json"

    def _load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict[str, dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")

    def rule_for(self, item: str) -> ShareRule:
        raw = self._load().get(item) or {}
        return ShareRule(
            scope=str(raw.get("scope") or PRIVATE),
            people=frozenset(raw.get("people") or ()),
            groups=frozenset(raw.get("groups") or ()))

    def share_with_anyone(self, item: str) -> ShareRule:
        return self._set(item, ShareRule(scope=ANYONE))

    def share_with_people(self, item: str, people: Iterable[str]) -> ShareRule:
        return self._set(item, ShareRule(scope=PEOPLE, people=frozenset(str(p) for p in people if p)))

    def share_with_group(self, item: str, group_id: str) -> ShareRule:
        return self._set(item, ShareRule(scope=GROUP, groups=frozenset({str(group_id)})))

    def make_private(self, item: str) -> ShareRule:
        return self._set(item, ShareRule(scope=PRIVATE))

    def _set(self, item: str, rule: ShareRule) -> ShareRule:
        data = self._load()
        data[item] = {"scope": rule.scope, "people": sorted(rule.people), "groups": sorted(rule.groups)}
        self._save(data)
        return rule
