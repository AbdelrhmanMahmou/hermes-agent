"""Structured memory on disk: one file per thing, with a header and links.

The flat store (MEMORY.md / USER.md) is a list of facts in the order they were saved.
That is enough to answer "what do I know about X" and nothing else: it has no notion
of a person, a company, a piece of work, a decision or a procedure, so it cannot be
navigated, linked, or kept current by kind.

This module is the file layer for those kinds:

    <root>/entities/people/<id>.md       a person
    <root>/entities/companies/<id>.md    a company or product
    <root>/entities/tools/<id>.md        software the owner uses
    <root>/workstreams/<id>.md           work in progress
    <root>/preferences/<id>.md           how the owner wants things done
    <root>/decisions/<id>.md             a choice, with what was rejected
    <root>/procedures/<id>.md            a multi-step workflow

Every file is YAML frontmatter + body, and links are ``[[id]]`` in the body. The id is
the file name, so a link resolves without a database: :func:`resolve` looks for
``<id>.md`` anywhere under the kind directories, and :func:`index` renders the backlink
map. Nothing here reads the network or a model, and nothing writes outside *root*.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Optional

logger = logging.getLogger(__name__)

KINDS = {
    "person": "entities/people",
    "company": "entities/companies",
    "tool": "entities/tools",
    "workstream": "workstreams",
    "preference": "preferences",
    "decision": "decisions",
    "procedure": "procedures",
}

# A parsed note, keyed by its file and its stamp. Every search used to re-read and re-parse
# every file (85 ms for 500 notes, almost all of it parsing); the parse is a pure function of
# the bytes, so the stamp (mtime, size, inode) is enough to know the cache is still right.
_NOTE_CACHE: dict[str, tuple[tuple[int, int, int], Note]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 4000

_LINK_RE = re.compile(r"\[\[([a-z0-9][a-z0-9/_-]*)\]\]")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


@dataclass
class Note:
    id: str
    kind: str
    title: str = ""
    aliases: list[str] = field(default_factory=list)
    body: str = ""
    updated_at: float = 0.0
    # A fact is true from somewhere until it stops being true. `valid_to` empty means
    # "still current"; a superseded note keeps its text and gains an end date instead of
    # being overwritten, because the old value is what explains the new one.
    valid_from: float = 0.0
    valid_to: Optional[float] = None
    supersedes: str = ""
    links: list[str] = field(default_factory=list)
    path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "title": self.title,
            "aliases": list(self.aliases), "links": list(self.links),
            "updated_at": self.updated_at, "valid_from": self.valid_from,
            "valid_to": self.valid_to, "supersedes": self.supersedes,
            "path": self.path, "body": self.body,
        }


def slug(text: str) -> str:
    """A stable id from a name: lowercase, dashes, no decoration."""
    out = re.sub(r"[^a-z0-9]+", "-", str(text or "").strip().lower()).strip("-")
    return out


def kind_dir(root: Path, kind: str) -> Path:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; one of {sorted(KINDS)}")
    return Path(root) / KINDS[kind]


def _quote(value: str) -> str:
    """YAML double-quoted scalar: a colon or a hash inside a title must stay literal."""
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def render(note: Note) -> str:
    lines = [
        "---",
        f"id: {note.id}",
        f"type: {note.kind}",
        f"title: {_quote(note.title or note.id)}",
    ]
    if note.aliases:
        lines.append("aliases: [" + ", ".join(_quote(a) for a in note.aliases) + "]")
    lines.append(f"updated_at: {int(note.updated_at or time.time())}")
    lines.append(f"valid_from: {int(note.valid_from or note.updated_at or time.time())}")
    if note.valid_to:
        lines.append(f"valid_to: {int(note.valid_to)}")
    if note.supersedes:
        lines.append(f"supersedes: {note.supersedes}")
    lines.append("---")
    lines.append("")
    body = (note.body or "").strip()
    lines.append(body if body else f"# {note.title or note.id}")
    return "\n".join(lines).rstrip() + "\n"


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def parse(text: str, *, path: str = "") -> Note:
    """Read one note. A missing or unreadable header yields an empty note, not a crash."""
    raw = str(text or "")
    meta: dict[str, Any] = {}
    body = raw
    if raw.startswith("---"):
        parts = raw.split("---", 2)
        if len(parts) >= 3:
            header, body = parts[1], parts[2]
            try:
                import yaml

                loaded = yaml.safe_load(header) or {}
                meta = loaded if isinstance(loaded, dict) else {}
            except Exception:
                logger.debug("memory_files.parse swallowed an exception", exc_info=True)
                meta = {}
    aliases = meta.get("aliases") or []
    note = Note(
        id=str(meta.get("id") or ""),
        kind=str(meta.get("type") or ""),
        title=str(meta.get("title") or ""),
        aliases=[str(a) for a in aliases] if isinstance(aliases, list) else [str(aliases)],
        body=body.strip(),
        updated_at=float(meta.get("updated_at") or 0),
        valid_from=_num(meta.get("valid_from")),
        valid_to=_num(meta.get("valid_to")) or None,
        supersedes=str(meta.get("supersedes") or ""),
        path=path,
    )
    note.links = sorted(set(_LINK_RE.findall(note.body)))
    return note


def write_note(
    root: Path,
    kind: str,
    note_id: str,
    *,
    title: str = "",
    body: str = "",
    aliases: Optional[Iterable[str]] = None,
) -> Path:
    """Create or replace one note. The id is the file name, so it is validated."""
    clean = str(note_id or "").strip()
    if not _ID_RE.match(clean):
        raise ValueError(f"id must be lowercase letters, digits and dashes: {clean!r}")
    target = kind_dir(root, kind) / f"{clean}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    existing = read_note(root, kind, clean)
    note = Note(
        id=clean, kind=kind, title=title or clean,
        aliases=[str(a) for a in (aliases or [])], body=body,
        updated_at=time.time(),
        valid_from=existing.valid_from if existing else time.time(),
        valid_to=existing.valid_to if existing else None,
        supersedes=existing.supersedes if existing else "",
        path=str(target),
    )
    note.links = sorted(set(_LINK_RE.findall(note.body)))
    from utils.files import atomic_write_text

    atomic_write_text(target, render(note))
    return target


def _stamp(path: Path) -> tuple[int, int, int]:
    try:
        info = path.stat()
    except OSError:
        return (0, 0, 0)
    return (info.st_mtime_ns, info.st_size, info.st_ino)


def _copy(note: Note) -> Note:
    """A note the caller may mutate without touching what the cache holds."""
    return dataclasses.replace(note, aliases=list(note.aliases), links=list(note.links))


def forget(path: Path) -> None:
    """Drop one file from the parse cache (used after a write that keeps its stamp)."""
    with _CACHE_LOCK:
        _NOTE_CACHE.pop(str(path), None)


def _read(path: Path) -> Note:
    """Parse a note file, reusing the parse when the file has not changed."""
    stamp = _stamp(path)
    key = str(path)
    with _CACHE_LOCK:
        hit = _NOTE_CACHE.get(key)
        if hit is not None and hit[0] == stamp:
            return _copy(hit[1])
    note = parse(path.read_text(encoding="utf-8", errors="replace"), path=key)
    with _CACHE_LOCK:
        if len(_NOTE_CACHE) >= _CACHE_MAX:
            _NOTE_CACHE.clear()
        _NOTE_CACHE[key] = (stamp, _copy(note))
    return note


def read_note(root: Path, kind: str, note_id: str) -> Optional[Note]:
    path = kind_dir(root, kind) / f"{note_id}.md"
    if not path.exists():
        return None
    return _read(path)


def notes(root: Path, kind: Optional[str] = None) -> list[Note]:
    """Every note, or every note of one kind, sorted by id."""
    kinds = [kind] if kind else list(KINDS)
    out: list[Note] = []
    for name in kinds:
        base = kind_dir(root, name)
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*.md")):
            if path.name.startswith("_"):
                continue  # _index.md is rendered, not a note
            note = _read(path)
            if not note.id:
                note.id = path.stem
            if not note.kind:
                note.kind = name
            out.append(note)
    return sorted(out, key=lambda n: (n.kind, n.id))


def resolve(root: Path, link: str) -> Optional[Note]:
    """The note a ``[[link]]`` points at, or None. The kind is not needed to resolve."""
    for note in notes(root):
        if note.id == link:
            return note
    return None


def dangling(root: Path, kind: Optional[str] = None) -> dict[str, list[str]]:
    """Links that point at nothing: a broken link is worse than no link."""
    known = {note.id for note in notes(root)}
    out: dict[str, list[str]] = {}
    for note in notes(root, kind):
        missing = [link for link in note.links if link not in known]
        if missing:
            out[note.id] = missing
    return out


def backlinks(root: Path, note_id: str) -> list[str]:
    """Every note that links to *note_id*."""
    return [note.id for note in notes(root) if note_id in note.links]


def search(root: Path, query: str, *, limit: int = 20, include_expired: bool = False,
           now: Optional[float] = None) -> list[Note]:
    """Substring search over ids, titles, aliases and bodies. Deterministic, no index.

    Expired notes are excluded by default: a superseded value answering a question is
    how a memory layer becomes wrong with confidence.
    """
    needle = str(query or "").strip().lower()
    if not needle:
        return []
    hits: list[Note] = []
    for note in notes(root):
        if not include_expired and not is_current(note, now=now):
            continue
        haystack = " ".join([note.id, note.title, " ".join(note.aliases), note.body]).lower()
        if needle in haystack:
            hits.append(note)
        if len(hits) >= limit:
            break
    return hits


def index(root: Path, kind: Optional[str] = None) -> str:
    """A readable index for one kind (or all), with backlink counts.

    Backlinks are counted in one pass over the store. Asking :func:`backlinks` per note meant
    re-reading every note once per note - 661 ms for 300 notes, and quadratic in a store that
    only grows.
    """
    rows = notes(root, kind)
    if not rows:
        return "_مفيش ملفات لسه._"
    inbound: dict[str, int] = {}
    for note in notes(root):
        for link in note.links:
            inbound[link] = inbound.get(link, 0) + 1
    lines = [f"# {kind or 'كل الملفات'}", ""]
    for note in rows:
        lines.append(
            f"- [[{note.id}]] — {note.title} (روابط: {len(note.links)}، "
            f"بيرجع له: {inbound.get(note.id, 0)})")
    return "\n".join(lines)


def write_index(root: Path, kind: Optional[str] = None) -> Path:
    base = kind_dir(root, kind) if kind else Path(root)
    base.mkdir(parents=True, exist_ok=True)
    path = base / "_index.md"
    from utils.files import atomic_write_text

    atomic_write_text(path, index(root, kind) + "\n")
    return path


# ── validity: a fact stops being true, it is not overwritten ────────────────


def is_current(note: Note, *, now: Optional[float] = None) -> bool:
    """Whether this note is still the truth at *now*."""
    if not note.valid_to:
        return True
    return float(note.valid_to) > float(now if now is not None else time.time())


def supersede(
    root: Path,
    kind: str,
    note_id: str,
    *,
    body: str,
    title: str = "",
    reason: str = "",
    now: Optional[float] = None,
) -> Path:
    """Close *note_id* at *now* and write its replacement as a new note.

    The replacement's id is ``<id>-<epoch>`` so the old file stays readable and the
    chain is obvious: the old value explains the new one, and deleting it would leave a
    fact with no history.
    """
    moment = float(now if now is not None else time.time())
    old = read_note(root, kind, note_id)
    if old is None:
        raise KeyError(note_id)
    stamped = dict(
        id=old.id, kind=old.kind, title=old.title, aliases=list(old.aliases), body=old.body,
        updated_at=old.updated_at, valid_from=old.valid_from or old.updated_at,
        valid_to=moment, supersedes=old.supersedes, links=list(old.links), path=old.path,
    )
    from utils.files import atomic_write_text

    atomic_write_text(Path(old.path), render(Note(**stamped)))
    new_id = f"{note_id}-{int(moment)}"
    target = kind_dir(root, kind) / f"{new_id}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    note = Note(
        id=new_id, kind=kind, title=title or old.title, aliases=list(old.aliases), body=body,
        updated_at=moment, valid_from=moment, supersedes=note_id, path=str(target),
    )
    note.links = sorted(set(_LINK_RE.findall(note.body)))
    if reason:
        note.body = f"{note.body.rstrip()}\n\n_({reason})_"
    atomic_write_text(target, render(note))
    return target


def current_notes(root: Path, kind: Optional[str] = None, *, now: Optional[float] = None) -> list[Note]:
    """Only the notes that are still true."""
    return [note for note in notes(root, kind) if is_current(note, now=now)]


def history(root: Path, kind: str, base_id: str) -> list[Note]:
    """The chain of a fact: the original and everything that superseded it, oldest first."""
    chain = [n for n in notes(root, kind) if n.id == base_id or n.supersedes == base_id]
    # follow further links so a chain of three reads in order
    seen = {n.id for n in chain}
    changed = True
    while changed:
        changed = False
        for note in notes(root, kind):
            if note.supersedes in seen and note.id not in seen:
                chain.append(note)
                seen.add(note.id)
                changed = True
    return sorted(chain, key=lambda n: (n.valid_from or n.updated_at, n.id))
