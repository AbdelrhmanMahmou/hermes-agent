"""Marking a record shareable from the chat he is in, and private again.

The rules existed (``gateway/sharing.py``) with no way to use them: every note was private and
stayed private because nothing could say otherwise. This is the way in: one command names a note
and who may see it.

    /share <the note> anyone                  - anybody who asks
    /share <the note> people <id> [<id> ...]  - only these people, by their own id on the platform
    /share <the note> group [<chat id>]       - only inside that group (this chat, when it is one)
    /share <the note> private                 - back to private
    /unshare <the note>                       - the same as private

A note is found by its id, its title, or the words it holds; the answer never confirms a note the
asker could not already see, and a name that matches nothing reads exactly like an empty result.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from gateway.sharing import ANYONE, FILE, FOLDER, GROUP, NOTE, PEOPLE, PRIVATE, TOOL, SharingStore
from gateway.user_scope import OWNER

# The same words a miss and a refusal use everywhere else: nothing here may confirm that a record
# exists to someone who may not see it.
NOTHING_THERE = "مفيش حاجة بالاسم ده."

USAGE = ("استخدم: /share [note|file|folder|tool] <الحاجة> anyone | people <id> [<id> …] | "
         "group [<chat id>] | private\nو/unshare <الحاجة> ترجّعها خاصة.")

_ANYONE_WORDS = {"anyone", "any", "everyone", "all", "الكل", "أي-حد", "اي-حد"}
_PRIVATE_WORDS = {"private", "none", "off", "خاص", "خاصة", "خاصه"}
_GROUP_WORDS = {"group", "here", "الجروب", "جروب"}
_PEOPLE_WORDS = {"people", "person", "with", "ناس", "ل"}

# Ids are whatever the platform uses for a person; a comma or a space separates them.
_ID_SPLIT = re.compile(r"[,\s]+")


# A kind is written first, and it is part of the grant: a note called "report" and a file called
# "report" are two different things to share.
_KIND_WORDS = {"note": NOTE, "file": FILE, "folder": FOLDER, "tool": TOOL,
               "نوتة": NOTE, "ملف": FILE, "فولدر": FOLDER, "أداة": TOOL}


@dataclass(frozen=True)
class ShareRequest:
    item: str
    scope: str
    people: tuple[str, ...] = ()
    group: str = ""
    kind: str = NOTE


def parse_share(arg: str, *, chat_id: str = "", chat_type: str = "") -> Optional[ShareRequest]:
    """The request in ``arg``, or None when it does not name a note and an audience.

    The audience is the last part of the line, so a note whose own name holds a word like "group"
    is still reachable: only the trailing words are read as the audience.
    """
    words = (arg or "").split()
    if not words:
        return None
    kind = NOTE
    if words[0].lower() in _KIND_WORDS and len(words) > 1:
        kind = _KIND_WORDS[words[0].lower()]
        words = words[1:]
    in_group = str(chat_type or "").lower() in {"group", "channel", "thread"}

    def rest(count: int) -> str:
        return " ".join(words[:-count]).strip()

    # people <id> [<id> ...]
    for index, word in enumerate(words):
        if word.lower() in _PEOPLE_WORDS and index > 0:
            people = tuple(part for part in _ID_SPLIT.split(" ".join(words[index + 1:])) if part)
            item = " ".join(words[:index]).strip()
            if item and people:
                return ShareRequest(item, PEOPLE, people=people, kind=kind)
    # @id ... : the platform's own way of naming someone
    if len(words) > 1 and all(word.startswith("@") for word in words[1:]):
        item = words[0]
        people = tuple(word.lstrip("@") for word in words[1:] if word.lstrip("@"))
        if people:
            return ShareRequest(item, PEOPLE, people=people, kind=kind)
    # group <chat id>: the id follows the word, so the audience is two words long
    if len(words) >= 3 and words[-2].lower() in _GROUP_WORDS:
        item = " ".join(words[:-2]).strip()
        if item:
            return ShareRequest(item, GROUP, group=words[-1], kind=kind)
    last = words[-1].lower().lstrip("@")
    if last in _ANYONE_WORDS:
        item = rest(1)
        return ShareRequest(item, ANYONE, kind=kind) if item else None
    if last in _PRIVATE_WORDS:
        item = rest(1)
        return ShareRequest(item, PRIVATE, kind=kind) if item else None
    if last in _GROUP_WORDS:
        item = rest(1)
        if not item:
            return None
        if in_group and chat_id:
            return ShareRequest(item, GROUP, group=str(chat_id), kind=kind)
        return ShareRequest(item, GROUP, kind=kind)  # a group id is required, and the reply asks for it
    return None


def find_item(root: Optional[Path], item: str, kind: str = NOTE):
    """``(found, candidates)`` for any kind. Only a note is looked up in his memory files.

    A file, a folder and a tool are named by the owner himself: he is naming the thing he means,
    so there is nothing to resolve and nothing to confirm. A tool must exist, or the grant would
    do nothing and he would never know.
    """
    if kind == NOTE:
        return find_note(root, item)
    if kind == TOOL:
        from tools import schemas
        from tools.registry import registry
        return ((item, []) if registry.get_entry(item) is not None else (None, []))
    return (item, [])


def find_note(root: Optional[Path], item: str):
    """``(note, candidates)``: the one note the words name, or the notes they could mean."""
    if root is None or not str(item or "").strip():
        return None, []
    from gateway import memory_files
    every = memory_files.notes(Path(root))
    wanted = memory_files.slug(item)
    for note in every:
        if note.id == wanted or note.id == item.strip():
            return note, []
    lowered = str(item).strip().lower()
    # A title that the words name exactly is decisive; a word that merely appears inside a title or
    # a body is not, because several notes can mention it.
    exact = [note for note in every
             if lowered in {(note.title or "").lower(), note.id.lower()}
             or lowered in [a.lower() for a in note.aliases]]
    hits = memory_files.search(Path(root), item, limit=6)
    if len(exact) == 1:
        return exact[0], []
    if len(hits) == 1:
        return hits[0], []
    return None, (exact or hits)


_KIND_LABELS = {NOTE: "النوتة", FILE: "الملف", FOLDER: "الفولدر", TOOL: "الأداة"}


def _describe(request: ShareRequest, note, *, chat_id: str) -> str:
    if request.kind != NOTE and not hasattr(note, "title"):
        title = str(note)
    else:
        title = (getattr(note, "title", "") or getattr(note, "id", "")) if note is not None else request.item
    if request.kind != NOTE:
        title = f"{_KIND_LABELS.get(request.kind, 'الحاجة')} «{title}»"
    if request.scope == ANYONE:
        return f"تمام — «{title}» بقت متاحة لأي حد يسأل عنها."
    if request.scope == PEOPLE:
        return f"تمام — «{title}» بقت متاحة لـ {', '.join(request.people)} بس."
    if request.scope == GROUP:
        if not request.group:
            return "قولي الجروب: /share <الحاجة> group <chat id>."
        where = "الجروب ده" if str(request.group) == str(chat_id) else f"الجروب {request.group}"
        return (f"تمام — «{title}» بقت متاحة جوّه {where} بس. "
                "برّه الجروب مش هتظهر لحد، ولا للي بيشاركك الجروب لو سأل لوحده.")
    return f"تمام — «{title}» رجعت خاصة. مفيش حد بيشوفها غيرك."


def handle_share(arg: str, *, role: str, source, memory_root: Optional[Path],
                 store: SharingStore, chat_id: str = "", chat_type: str = "",
                 audit=None, actor: str = "", registry=None) -> str:
    """Run one /share or /unshare line. The reply is the whole result: nothing else is written."""
    if role != OWNER:
        # A command, not a record: saying it is the owner's tells the asker nothing about data.
        return "الأمر ده للمالك بس."
    words = (arg or "").strip().split()
    if words and words[0].lower() in {"link", "اربط", "ربط"}:
        if len(words) < 3 or registry is None:
            return "استخدم: /share link <الاسم> <platform:id> [<platform:id> …]"
        record = registry.link(words[1], [w for w in words[2:] if ":" in w])
        return f"تمام — {record.get('name') or words[1]}: {', '.join(record.get('handles') or [])}."
    if words and words[0].lower() in {"people", "الناس", "ناس"}:
        linked = registry.people() if registry is not None else {}
        if not linked:
            return "مفيش حد مربوط بلسه. استخدم: /share link <الاسم> <platform:id>"
        return "\n".join(f"- {rec.get('name') or pid}: {', '.join(rec.get('handles') or [])}"
                         for pid, rec in sorted(linked.items()))
    if words and words[0].lower() in {"log", "السجل", "سجل"}:
        limit = 20
        if len(words) > 1 and words[1].isdigit():
            limit = max(1, min(int(words[1]), 50))
        return audit.render(limit) if audit is not None else "مفيش حاجة في السجل لسه."
    request = parse_share(arg, chat_id=chat_id, chat_type=chat_type)
    if request is None:
        return USAGE
    if request.scope == GROUP and not request.group:
        return "قولي الجروب: /share <الحاجة> group <chat id>."
    found, candidates = find_item(memory_root, request.item, request.kind)
    if found is None:
        if not candidates:
            return NOTHING_THERE
        names = "، ".join(sorted({(c.title or c.id) for c in candidates})[:5])
        return f"فيه أكتر من حاجة بالاسم ده: {names}. حدد أكتر."
    item_id = getattr(found, "id", "") or str(found)
    kind = request.kind
    if request.scope == ANYONE:
        store.share_with_anyone(item_id, kind)
    elif request.scope == PEOPLE:
        # A grant names a PERSON: a linked handle is stored as the person, so the same grant works
        # from every platform that person writes from.
        people = []
        for handle in request.people:
            person = registry.resolve(handle) if registry is not None else None
            if person is None and ":" in handle and registry is not None:
                platform, _, user_id = handle.partition(":")
                person = registry.person_for(platform, user_id)
            people.append(person or handle)
        store.share_with_people(item_id, people, kind)
    elif request.scope == GROUP:
        store.share_with_group(item_id, request.group, kind)
    else:
        store.revoke(item_id, kind)
    if audit is not None:
        audience = request.scope
        if request.scope == PEOPLE:
            audience = "people:" + ",".join(people)
        elif request.scope == GROUP:
            audience = f"group:{request.group}"
        audit.record("share" if request.scope != PRIVATE else "revoke", kind=kind, item=item_id,
                     audience=audience, actor=actor, group=request.group or "")
    return _describe(request, found, chat_id=chat_id)
