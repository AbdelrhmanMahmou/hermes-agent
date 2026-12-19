"""The golden set runs, reports a failure instead of raising, and leaves a trace."""

from __future__ import annotations

import sqlite3

from evals import golden_tasks
from gateway import event_log, tracing


def test_every_golden_task_passes():
    report = golden_tasks.run_all()
    assert report["failed"] == 0, [row for row in report["tasks"] if row["status"] == "failed"]
    assert report["total"] >= 6


def test_a_failing_task_is_reported_not_raised(monkeypatch):
    def broken(_workdir):
        raise AssertionError("اتكسر")

    monkeypatch.setattr(golden_tasks, "tasks", lambda: [
        golden_tasks.GoldenTask("good", "شغال", lambda _d: None),
        golden_tasks.GoldenTask("bad", "مكسور", broken),
    ])
    report = golden_tasks.run_all()
    assert report["passed"] == 1 and report["failed"] == 1
    bad = next(row for row in report["tasks"] if row["name"] == "bad")
    assert "اتكسر" in bad["error"]


def test_the_run_leaves_a_trace_with_one_span_per_task():
    conn = sqlite3.connect(":memory:")
    try:
        event_log.ensure_schema(conn)
        report = golden_tasks.run_all(conn=conn)
        rows = tracing.read_trace(conn, report["trace_id"])
    finally:
        conn.close()
    assert rows[0]["name"] == "golden.run"
    assert len(rows) == report["total"] + 1
    assert all(row["status"] == "ok" for row in rows)


def test_only_runs_the_named_task():
    report = golden_tasks.run_all(selected=["memory.vectors"])
    assert [row["name"] for row in report["tasks"]] == ["memory.vectors"]
