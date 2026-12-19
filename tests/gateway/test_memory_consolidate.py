"""The nightly pass: repair what the incremental writes could not finish."""

from __future__ import annotations

import json

import pytest

from gateway import memory_consolidate as mc
from gateway import memory_files as mf
from gateway import memory_inbox as inbox


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "memory"


def _raw_note(root, kind, note_id, header_extra, body):
    """Write a note file directly, the way an older version of the store would have."""
    base = mf.kind_dir(root, kind)
    base.mkdir(parents=True, exist_ok=True)
    path = base / f"{note_id}.md"
    path.write_text(
        "---\n" + f"id: {note_id}\ntype: {kind}\ntitle: \"{note_id}\"\n" + header_extra
        + "---\n\n" + body + "\n",
        encoding="utf-8",
    )
    return path


def test_a_legacy_note_gets_a_start_date(root):
    _raw_note(root, "preference", "old", "updated_at: 1700000000\n", "قديم")
    report = mc.run(root, now=1_800_000_000)
    note = mf.read_note(root, "preference", "old")
    assert note.valid_from == 1_700_000_000
    assert "old" in report["backfilled"]


def test_a_half_finished_supersede_is_closed(root):
    _raw_note(root, "preference", "p1", "updated_at: 1700000000\nvalid_from: 1700000000\n", "old")
    _raw_note(root, "preference", "p1-1799999999", "valid_from: 1799999999\nsupersedes: p1\n", "new")
    report = mc.run(root, now=1_800_000_000)
    assert mf.read_note(root, "preference", "p1").valid_to == 1_799_999_999
    assert "p1" in report["closed"]


def test_identical_current_notes_are_closed_against_the_older(root):
    body = "بيحب يشتغل بالليل ومش بيحب الاجتماعات الصبح خالص"
    mf.write_note(root, "preference", "a-first", title="a", body=body)
    mf.write_note(root, "preference", "b-second", title="b", body=body)
    report = mc.run(root, now=1_800_000_000)
    assert mf.is_current(mf.read_note(root, "preference", "a-first"), now=1_800_000_000)
    assert not mf.is_current(mf.read_note(root, "preference", "b-second"), now=1_800_000_000)
    assert report["duplicates"]


def test_consolidation_never_deletes_text(root):
    body = "قرار إننا هنمشي بخطة الواجهة الجديدة قبل نهاية الشهر"
    mf.write_note(root, "decision", "a-first", title="a", body=body)
    mf.write_note(root, "decision", "b-second", title="b", body=body)
    mc.run(root, now=1_800_000_000)
    second = mf.read_note(root, "decision", "b-second")
    assert second is not None and body in second.body


def test_running_twice_changes_nothing(root):
    body = "بيشتغل من القاهرة وبيصحى بدري دايماً"
    mf.write_note(root, "preference", "a-first", title="a", body=body)
    mf.write_note(root, "preference", "b-second", title="b", body=body)
    _raw_note(root, "person", "x", "updated_at: 1700000000\n", "قصة")
    mc.run(root, now=1_800_000_000)
    again = mc.run(root, now=1_800_000_100)
    assert again["backfilled"] == [] and again["closed"] == [] and again["duplicates"] == []


def test_an_expired_note_is_left_alone(root):
    mf.write_note(root, "preference", "p1", title="p1", body="قديم")
    mf.supersede(root, "preference", "p1", body="جديد", now=1_799_999_000)
    before = mf.read_note(root, "preference", "p1")
    mc.run(root, now=1_800_000_000)
    after = mf.read_note(root, "preference", "p1")
    assert after.valid_to == before.valid_to


def test_dangling_links_are_reported_not_removed(root):
    mf.write_note(root, "person", "sara", title="سارة", body="بتشتغل مع [[nobody]]")
    report = mc.run(root, now=1_800_000_000)
    assert report["dangling"] == {"sara": ["nobody"]}
    assert "[[nobody]]" in mf.read_note(root, "person", "sara").body


def test_a_missing_root_does_not_raise(tmp_path):
    report = mc.run(tmp_path / "nope", now=1_800_000_000)
    assert report["notes"] == 0


def test_run_if_due_runs_once_a_day(root):
    mf.write_note(root, "preference", "p1", title="p1", body="x")
    first = mc.run_if_due(root, now=1_800_000_000)
    assert first is not None
    assert mc.run_if_due(root, now=1_800_000_100) is None
    assert mc.run_if_due(root, now=1_800_000_000 + 25 * 3600) is not None


def test_run_if_due_never_raises_on_a_broken_root(tmp_path):
    blocker = tmp_path / "file-not-dir"
    blocker.write_text("x", encoding="utf-8")
    assert mc.run_if_due(blocker, now=1_800_000_000) is None


def test_the_pass_leaves_a_written_report(root):
    mf.write_note(root, "preference", "p1", title="p1", body="x")
    mc.run(root, now=1_800_000_000)
    report = json.loads((root / ".consolidation.json").read_text(encoding="utf-8"))
    assert report["last_run"] == 1_800_000_000
    assert (root / "_consolidation.md").exists()


def test_a_stale_workstream_is_reported_not_touched(root):
    old = 1_700_000_000
    _raw_note(root, "workstream", "w1", f"updated_at: {old}\nvalid_from: {old}\n", "شغل قديم")
    report = mc.run(root, now=1_800_000_000)
    assert "w1" in report["stale"]
    assert mf.is_current(mf.read_note(root, "workstream", "w1"), now=1_800_000_000)


def test_a_failed_ingest_does_not_lose_the_pending_messages(root, monkeypatch):
    """The inbox is emptied only after the words were actually recorded."""
    from gateway import memory_ingest

    inbox.remember("عايز التقارير تبقى بالعربي دايماً", at=1_800_000_000, root=root)

    def explode(*_args, **_kwargs):
        raise RuntimeError("الكتابة وقعت")

    monkeypatch.setattr(memory_ingest, "apply", explode)
    mc.run(root, now=1_800_000_001)
    assert inbox.drain(root) == [("عايز التقارير تبقى بالعربي دايماً", 1_800_000_000.0)]
