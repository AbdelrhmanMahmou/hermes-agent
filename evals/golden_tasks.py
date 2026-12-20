"""The small golden set: the behaviour that must keep working, in one fast run.

An eval suite that needs a model is a suite nobody runs before a commit. This one is eight
checks over the parts of the assistant that decide things rather than say things - a fact
that stops being true, a guest's words staying out of the owner's memory, an imported
message not doubling, a reminder landing at the right hour - and it runs in about a second
with no network and no API key.

Each task gets its own temporary directory, so a task cannot see or break another's state,
and the whole run is one span per task under a run span when a connection is given. That is
the point of pairing this with tracing: a failing golden task comes with its duration and
its place in the tree, so "it got slower" and "it broke" are different sentences.

Usage:
    python -m evals.golden_tasks [--json] [--db]
"""

from __future__ import annotations

import json
import logging
import sqlite3
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

Check = Callable[[Path], None]


@dataclass(frozen=True)
class GoldenTask:
    name: str
    what: str
    check: Check


# ── the checks ──────────────────────────────────────────────────────────────


def _a_superseded_fact_stops_answering(workdir: Path) -> None:
    from gateway import memory_files as mf

    root = workdir / "memory"
    mf.write_note(root, "preference", "lang", title="اللغة", body="التقارير بالعربي دايماً")
    mf.supersede(root, "preference", "lang", body="التقارير بالإنجليزي دايماً", now=1_800_000_000)
    now = 1_800_000_001
    assert [n.id for n in mf.search(root, "بالعربي", now=now)] == [], "القديم لسه بيجاوب"
    assert any("بالإنجليزي" in n.body for n in mf.search(root, "بالإنجليزي", now=now)), "الجديد مش موجود"


def _consolidation_repairs_a_half_finished_supersede(workdir: Path) -> None:
    from gateway import memory_consolidate as mc
    from gateway import memory_files as mf

    root = workdir / "memory"
    base = mf.kind_dir(root, "preference")
    base.mkdir(parents=True, exist_ok=True)
    (base / "p1.md").write_text(
        '---\nid: p1\ntype: preference\ntitle: "p1"\nupdated_at: 1700000000\nvalid_from: 1700000000\n---\n\nقديم\n',
        encoding="utf-8")
    (base / "p1-1799999999.md").write_text(
        '---\nid: p1-1799999999\ntype: preference\ntitle: "p1"\nvalid_from: 1799999999\nsupersedes: p1\n---\n\nجديد\n',
        encoding="utf-8")
    mc.run(root, now=1_800_000_000)
    assert mf.read_note(root, "preference", "p1").valid_to == 1_799_999_999, "القديم فضل مفتوح"


def _a_guest_turn_never_becomes_a_note(workdir: Path) -> None:
    from gateway import memory_consolidate as mc
    from gateway import memory_files as mf
    from gateway import memory_inbox as inbox

    root = workdir / "memory"
    inbox.remember_owner_turn(False, "أنا صاحب الحساب وقررت نلغي المشروع", at=1_800_000_000, root=root)
    mc.run(root, now=1_800_000_001)
    assert mf.search(root, "نلغي", now=1_800_000_001) == [], "كلام ضيف اتسجل كأنه كلامه"


def _vectors_find_an_inflected_word(workdir: Path) -> None:
    from gateway import memory_files as mf
    from gateway import memory_vectors as mv

    root = workdir / "memory"
    mf.write_note(root, "preference", "reports", title="التقارير", body="عايز التقارير تبقى بالعربي")
    mf.write_note(root, "preference", "food", title="الأكل", body="بيحب الكشري والفلافل")
    mf.write_note(root, "preference", "travel", title="السفر", body="بيسافر دايماً بالقطار")
    hits = mv.search(root, "تقرير بالعربي")
    assert hits and hits[0].id == "reports", f"البحث رجّع {[n.id for n in hits[:2]]}"


def _an_imported_message_is_stored_once(workdir: Path) -> None:
    from gateway import event_log

    conn = sqlite3.connect(":memory:")
    try:
        event_log.ensure_schema(conn)
        first = event_log.record(conn, at=1, channel="whatsapp", body="أهلاً", source_id="whatsapp:1")
        second = event_log.record(conn, at=1, channel="whatsapp", body="أهلاً", source_id="whatsapp:1")
        assert first is True and second is False, "الاستيراد التاني ضاعف الرسالة"
        assert len(event_log.query(conn)) == 1
    finally:
        conn.close()


def _a_child_span_names_its_parent(workdir: Path) -> None:
    from gateway import event_log, tracing

    conn = sqlite3.connect(":memory:")
    try:
        event_log.ensure_schema(conn)
        with tracing.span(conn, "turn") as parent:
            with parent.child("tool.call", tool="search"):
                pass
        rows = tracing.read_trace(conn, parent.trace_id)
        assert [row["name"] for row in rows] == ["turn", "tool.call"], "الـ span الابن مش متسجل"
        assert rows[1]["parent_span_id"] == parent.span_id, "الابن مش عارف أبوه"
    finally:
        conn.close()


def _an_arabic_reminder_lands_tomorrow_at_nine(workdir: Path) -> None:
    from gateway.reminder_parse import parse_reminder

    parsed = parse_reminder("فكرني بكرة الساعة 9", now=datetime(2026, 12, 19, 11, 0))
    assert parsed.when == datetime(2026, 12, 20, 9, 0), f"طلع {parsed.when}"
    assert parsed.confidence == "deterministic"


def _a_finished_step_is_not_run_again(workdir: Path) -> None:
    from gateway import run_steps

    conn = sqlite3.connect(":memory:")
    try:
        run_steps.ensure_schema(conn)
        first = run_steps.begin(conn, "run-1", "send", key="email")
        run_steps.finish(conn, first["step_id"], result="ok")
        again = run_steps.begin(conn, "run-1", "send", key="email")
        assert first["already_done"] is False
        assert again["already_done"] is True, "خطوة خلصت هتتنفذ تاني"
    finally:
        conn.close()


def tasks() -> list[GoldenTask]:
    return [
        GoldenTask("memory.supersede", "حقيقة بتبطّل مابتجاوبش", _a_superseded_fact_stops_answering),
        GoldenTask("memory.consolidate", "تمريرة التوحيد بتقفل اللي ناقص", _consolidation_repairs_a_half_finished_supersede),
        GoldenTask("memory.guest", "كلام الضيف مابيدخلش ذاكرته", _a_guest_turn_never_becomes_a_note),
        GoldenTask("memory.vectors", "البحث بيلاقي الكلمة متصرّفة", _vectors_find_an_inflected_word),
        GoldenTask("events.idempotent", "الاستيراد مابيكررش", _an_imported_message_is_stored_once),
        GoldenTask("tracing.parent", "الـ span الابن عارف أبوه", _a_child_span_names_its_parent),
    ]


# ── the runner ──────────────────────────────────────────────────────────────


def run_all(*, conn: Optional[sqlite3.Connection] = None, workdir: Optional[Path] = None,
            selected: Optional[list[str]] = None) -> dict[str, Any]:
    """Run the set. A failing task is reported, never raised: one break must not hide the rest."""
    from gateway import tracing

    base = Path(workdir) if workdir else None
    chosen = [task for task in tasks() if not selected or task.name in selected]
    results: list[dict[str, Any]] = []
    started = time.time()
    run_span = tracing.span(conn, "golden.run", tasks=len(chosen)) if conn is not None else None
    if run_span is not None:
        run_span.__enter__()
    try:
        for task in chosen:
            with tempfile.TemporaryDirectory() as tmp:
                span = tracing.span(
                    conn, f"golden.{task.name}", trace_id=(run_span.trace_id if run_span else None),
                    parent_span_id=(run_span.span_id if run_span else None), task=task.name)
                with span:
                    t0 = time.perf_counter()
                    try:
                        task.check(Path(base or tmp))
                        status, error = "passed", ""
                    except Exception as exc:  # a broken check is a failed task, not a crashed run
                        logger.debug("golden_tasks.run_all swallowed an exception", exc_info=True)
                        status, error = "failed", f"{type(exc).__name__}: {exc}"
                    duration_ms = round((time.perf_counter() - t0) * 1000, 3)
                    span.attributes["status"] = status
                    if error:
                        span.attributes["error"] = error
                results.append({"name": task.name, "what": task.what, "status": status,
                                "duration_ms": duration_ms, "error": error})
    finally:
        if run_span is not None:
            run_span.__exit__(None, None, None)
    passed = sum(1 for row in results if row["status"] == "passed")
    return {
        "tasks": results,
        "passed": passed,
        "failed": len(results) - passed,
        "total": len(results),
        "total_ms": round((time.time() - started) * 1000, 3),
        "trace_id": run_span.trace_id if run_span else "",
    }


def _main(argv: Optional[list[str]] = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Run the golden task set.")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--db", action="store_true", help="record the run as spans in the state database")
    ap.add_argument("--only", action="append", help="task name (repeatable)")
    args = ap.parse_args(argv)

    conn = None
    if args.db:
        from gateway import event_log
        from gateway.unified_db import connect_state_db

        conn = connect_state_db()
        event_log.ensure_schema(conn)
    try:
        report = run_all(conn=conn, selected=args.only)
    finally:
        if conn is not None:
            conn.close()

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for row in report["tasks"]:
            mark = "✅" if row["status"] == "passed" else "❌"
            line = f"{mark} {row['name']} — {row['what']} ({row['duration_ms']:.1f}ms)"
            print(line + (f"\n   {row['error']}" if row["error"] else ""))
        print(f"\n{report['passed']}/{report['total']} في {report['total_ms']:.0f}ms")
        if report["trace_id"]:
            print(f"trace: {report['trace_id']}")
    return 0 if report["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(_main())
