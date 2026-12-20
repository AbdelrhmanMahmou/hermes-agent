"""Private by default, with per-item sharing at the granularity of a person or a group.

A record is invisible to everyone but its owner until the owner marks it shareable. A share names
who may see it: anyone, specific people, or a specific group. A group share is not a personal one -
someone who merely shares a group with the owner sees a group-shared item only inside that group.

Sharing is also per KIND, and one kind never implies another: a note, a file, a folder and a tool
are four different grants. Granting a note called ``report`` says nothing about a file called
``report``; granting a folder says nothing about the notes inside it. The rule is stored under
``<kind>:<item>`` so a lookup can only ever find the grant for the thing that was asked about.
"""

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

logger = logging.getLogger(__name__)

ANYONE, PEOPLE, GROUP, PRIVATE = "anyone", "people", "group", "private"

NOTE, FILE, FOLDER, TOOL = "note", "file", "folder", "tool"
KINDS: tuple[str, ...] = (NOTE, FILE, FOLDER, TOOL)


@dataclass(frozen=True)
class ShareRule:
    """Who may see one record, as the owner set it."""

    scope: str = PRIVATE
    people: frozenset[str] = field(default_factory=frozenset)
    groups: frozenset[str] = field(default_factory=frozenset)
    kind: str = NOTE
    item: str = ""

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


def rule_key(kind: str, item: str) -> str:
    """The store key for one grant. The kind is part of the key, so kinds cannot be confused."""
    return f"{kind or NOTE}:{item}"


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

    def rule_for(self, item: str, kind: str = NOTE) -> ShareRule:
        """The rule for this kind of thing only. A bare key is a note, as older stores wrote it."""
        data = self._load()
        raw = data.get(rule_key(kind, item))
        if raw is None and kind == NOTE:
            raw = data.get(item)  # a rule written before grants had kinds: it was always a note
        raw = raw or {}
        return ShareRule(
            scope=str(raw.get("scope") or PRIVATE),
            people=frozenset(raw.get("people") or ()),
            groups=frozenset(raw.get("groups") or ()),
            kind=kind, item=item)

    def grants(self, kind: Optional[str] = None) -> dict[str, ShareRule]:
        """Every grant, or every grant of one kind: ``{"item": rule}`` (shared ones only)."""
        out: dict[str, ShareRule] = {}
        for key, raw in self._load().items():
            this_kind, _, item = key.partition(":")
            if not item:  # a pre-kind key: a note
                this_kind, item = NOTE, key
            if kind is not None and this_kind != kind:
                continue
            rule = ShareRule(
                scope=str(raw.get("scope") or PRIVATE),
                people=frozenset(raw.get("people") or ()),
                groups=frozenset(raw.get("groups") or ()),
                kind=this_kind, item=item)
            if rule.scope != PRIVATE:
                out[item] = rule
        return out

    def share_with_anyone(self, item: str, kind: str = NOTE) -> ShareRule:
        return self._set(item, ShareRule(scope=ANYONE, kind=kind, item=item), kind)

    def share_with_people(self, item: str, people: Iterable[str], kind: str = NOTE) -> ShareRule:
        return self._set(item, ShareRule(scope=PEOPLE, people=frozenset(str(p) for p in people if p),
                                         kind=kind, item=item), kind)

    def share_with_group(self, item: str, group_id: str, kind: str = NOTE) -> ShareRule:
        return self._set(item, ShareRule(scope=GROUP, groups=frozenset({str(group_id)}),
                                         kind=kind, item=item), kind)

    def make_private(self, item: str, kind: str = NOTE) -> ShareRule:
        return self._set(item, ShareRule(scope=PRIVATE, kind=kind, item=item), kind)

    def revoke(self, item: str, kind: str = NOTE) -> bool:
        """Take the grant back: the key is removed, so nothing is left to read.

        Returns whether there was a grant to remove. The next read by the person it was shared
        with finds nothing at all - the same words an empty result gives.
        """
        data = self._load()
        removed = False
        for key in (rule_key(kind, item), item if kind == NOTE else None):
            if key and key in data:
                data.pop(key)
                removed = True
        if removed:
            self._save(data)
        return removed

    def _set(self, item: str, rule: ShareRule, kind: str = NOTE) -> ShareRule:
        data = self._load()
        key = rule_key(kind, item)
        # A bare note key from an older store is folded into the kinded one, so a note cannot end up
        # with two rules that disagree.
        if kind == NOTE:
            data.pop(item, None)
        data[key] = {"scope": rule.scope, "people": sorted(rule.people), "groups": sorted(rule.groups)}
        self._save(data)
        return rule
