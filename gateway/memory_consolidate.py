"""The nightly pass over the memory files: repair, dedupe, and index.

Writing a note is incremental and can be interrupted. Two things therefore go wrong over
time, and neither needs a model to fix:

* a note written before validity existed has no ``valid_from``, so nothing can tell when
  it started being true;
* a supersede is two writes - close the old note, then write the new one - and a crash
  between them leaves the old note open while its replacement already exists, which reads
  as two contradictory facts that are both current.

So this pass repairs headers, closes an open note whose replacement already exists,
closes exact duplicates (the same text recorded twice under two ids), rewrites the
per-kind index, and reports what it will not touch: links that point at nothing and
workstreams nobody has updated in months.

Nothing here deletes a note or rewrites a body. A note that stops being true keeps its
text and gains an end date; the pass only ever adds dates and rebuilds indexes, which is
why it can run unattended and why running it twice changes nothing.
"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any, Optional

from gateway import memory_files, memory_ingest, memory_inbox, memory_vectors

logger = logging.getLogger(__name__)

STATE_FILE = ".consolidation.json"
REPORT_FILE = "_consolidation.md"
# A duplicate body has to be long enough that an accidental collision is not plausible.
_MIN_DUPLICATE_BODY = 40
# A workstream nobody has touched for this long is reported, never closed: only the owner
# knows whether the work stopped or the note did.
_STALE_WORKSTREAM_DAYS = 90


def _normal(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def _rewrite(note: memory_files.Note) -> None:
    from utils.files import atomic_write_text

    atomic_write_text(Path(note.path), memory_files.render(note))


def _empty_report() -> dict[str, Any]:
    return {
        "notes": 0, "backfilled": [], "closed": [], "duplicates": [],
        "dangling": {}, "stale": [], "indexes": [], "ingested": [], "indexed": 0,
    }


def run(root: Path, *, now: Optional[float] = None) -> dict[str, Any]:
    """One pass over *root*. Idempotent: a second run over the same state does nothing."""
    moment = float(now if now is not None else time.time())
    report = _empty_report()
    root = Path(root)
    if not root.is_dir():
        return report

    # 0. What the owner said since the last pass becomes notes first, so the repairs and the
    #    index below cover the new ones too.
    report["ingested"] = _drain_inbox(root)

    everything = memory_files.notes(root)
    report["notes"] = len(everything)

    # 1. A note from before validity existed starts being true when it was last written.
    for note in everything:
        if note.valid_from:
            continue
        start = note.updated_at or _mtime(note.path) or moment
        note.valid_from = start
        note.updated_at = note.updated_at or start
        _rewrite(note)
        report["backfilled"].append(note.id)

    # 2. An open note whose replacement already exists was closed by a write that did not
    #    finish. Close it at the moment the replacement started.
    everything = memory_files.notes(root)
    for note in everything:
        if note.valid_to:
            continue
        successors = [n for n in everything if n.supersedes == note.id and n.id != note.id]
        if not successors:
            continue
        heir = min(successors, key=lambda n: n.valid_from or n.updated_at or moment)
        note.valid_to = heir.valid_from or note.updated_at or moment
        _rewrite(note)
        report["closed"].append(note.id)

    # 3. The same text under two ids is one fact recorded twice. Keep the older, close the
    #    newer at the moment it arrived: it never added anything.
    everything = memory_files.notes(root)
    groups: dict[tuple[str, str], list[memory_files.Note]] = {}
    for note in everything:
        if not memory_files.is_current(note, now=moment):
            continue
        body = _normal(note.body)
        if len(body) < _MIN_DUPLICATE_BODY:
            continue
        groups.setdefault((note.kind, body), []).append(note)
    for (kind, _body), group in sorted(groups.items()):
        if len(group) < 2:
            continue
        group.sort(key=lambda n: (n.valid_from or n.updated_at or moment, n.id))
        keeper = group[0]
        for duplicate in group[1:]:
            duplicate.valid_to = duplicate.valid_from or duplicate.updated_at or moment
            _rewrite(duplicate)
            report["duplicates"].append(
                {"kind": kind, "kept": keeper.id, "closed": duplicate.id}
            )

    # 4. Indexes, and the two things the pass only reports.
    for kind in memory_files.KINDS:
        if memory_files.kind_dir(root, kind).is_dir():
            report["indexes"].append(str(memory_files.write_index(root, kind)))
    report["indexed"] = memory_vectors.build_index(root, now=moment)["count"]
    report["dangling"] = memory_files.dangling(root)
    report["stale"] = sorted(
        note.id
        for note in memory_files.current_notes(root, "workstream", now=moment)
        if moment - (note.updated_at or note.valid_from or moment) > _STALE_WORKSTREAM_DAYS * 86400
    )

    _write_state(root, moment, report)
    return report


def _drain_inbox(root: Path) -> list[str]:
    """Turn the pending owner messages into notes. Returns what was written or revived.

    The inbox is emptied only after the notes exist: a failure here must leave his words where
    the next pass can find them, and it must not stop the repairs below from running.
    """
    pending = memory_inbox.drain(root, delete=False)
    if not pending:
        return []
    messages = [memory_ingest.Message(text=text, at=at, role="owner") for text, at in pending]
    try:
        result = memory_ingest.apply(root, memory_ingest.extract(messages))
    except Exception as exc:  # a broken ingest keeps the inbox, never aborts the pass
        logger.debug("memory ingest skipped, inbox kept: %s", exc, exc_info=True)
        return []
    memory_inbox.clear(root)
    return list(result.get("written") or []) + list(result.get("revived") or [])


def _mtime(path: str) -> float:
    try:
        return float(Path(path).stat().st_mtime)
    except OSError:
        return 0.0


def _write_state(root: Path, moment: float, report: dict[str, Any]) -> None:
    from utils.files import atomic_write_text

    state = {
        "last_run": moment,
        "notes": report["notes"],
        "backfilled": len(report["backfilled"]),
        "closed": len(report["closed"]),
        "duplicates": len(report["duplicates"]),
        "dangling": len(report["dangling"]),
        "stale": len(report["stale"]),
        "ingested": len(report["ingested"]),
        "indexed": report["indexed"],
    }
    try:
        atomic_write_text(Path(root) / STATE_FILE, json.dumps(state, ensure_ascii=False) + "\n")
        atomic_write_text(Path(root) / REPORT_FILE, _render_report(moment, report))
    except OSError as exc:
        logger.debug("consolidation report not written: %s", exc)


def _render_report(moment: float, report: dict[str, Any]) -> str:
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(moment))
    lines = [
        f"# آخر تمريرة توحيد — {stamp}",
        "",
        f"- ملفات: {report['notes']}",
        f"- ملاحظات جديدة من كلامه: {len(report['ingested'])}",
        f"- ملفات اتلغمت: {report['indexed']}",
        f"- اتظبط تاريخ بدايتها: {len(report['backfilled'])}",
        f"- اتقفلت لأن بديلها موجود: {len(report['closed'])}",
        f"- مكرّرة اتقفلت: {len(report['duplicates'])}",
        f"- روابط بايظة: {len(report['dangling'])}",
        f"- شغل قديم محتاج مراجعة: {len(report['stale'])}",
        "",
        "الملف ده بيتكتب كل تمريرة. مفيش نص بيتمسح، والحقيقة اللي بتبطّل بتاخد تاريخ نهاية بس.",
    ]
    for item in report["duplicates"]:
        lines.append(f"- مكرّر: `{item['closed']}` اتقفل لصالح `{item['kept']}`")
    for note_id, links in sorted(report["dangling"].items()):
        lines.append(f"- رابط بايظ في `{note_id}`: " + ", ".join(f"`{link}`" for link in links))
    return "\n".join(lines) + "\n"


def run_if_due(
    root: Path,
    *,
    min_interval_hours: float = 24.0,
    now: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    """Run the pass at most once per interval. Never raises: housekeeping must not break a start."""
    moment = float(now if now is not None else time.time())
    try:
        root = Path(root)
        if not root.is_dir():
            return None
        last = 0.0
        try:
            state = json.loads((root / STATE_FILE).read_text(encoding="utf-8"))
            last = float(state.get("last_run") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            last = 0.0
        if last and moment - last < float(min_interval_hours) * 3600.0:
            return None
        return run(root, now=moment)
    except Exception as exc:  # a memory repair must never take the process down
        logger.debug("memory consolidation skipped: %s", exc)
        return None
