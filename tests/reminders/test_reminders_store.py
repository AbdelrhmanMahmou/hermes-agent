"""Each speaker's reminders live in their own file, and survive a half-written one."""

import json
from pathlib import Path
from datetime import UTC, datetime

from gateway.user_scope import Identity, UserScope
from reminders import store as store_mod

NOW = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)


def _scope(tmp_path, user_id="111", role="guest"):
    return UserScope(Identity("whatsapp", user_id, role), base=tmp_path)


def _record(reminder_id="rmd_1", due_at="2026-12-20T10:05:00+00:00"):
    return {"id": reminder_id, "kind": "timer", "text": "اتصل بأمك", "status": store_mod.PENDING,
            "due_at": due_at, "route": {"platform": "whatsapp", "chat_id": "111"}}


def test_a_store_is_the_speakers_own_folder(tmp_path):
    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))

    assert store.path == tmp_path / _scope(tmp_path).identity.key / "utility" / store_mod.FILE_NAME


def test_a_blocked_speaker_gets_no_store_at_all(tmp_path):
    import pytest
    from gateway.user_scope import ScopeRefusal

    with pytest.raises(ScopeRefusal):
        store_mod.ReminderStore.for_scope(_scope(tmp_path, role="blocked"))


def test_two_speakers_never_see_each_others_reminders(tmp_path):
    mine = store_mod.ReminderStore.for_scope(_scope(tmp_path, "111"))
    theirs = store_mod.ReminderStore.for_scope(_scope(tmp_path, "222"))

    with mine.edit() as data:
        data["reminders"].append(_record())

    assert [record["id"] for record in store_mod.pending(mine.load())] == ["rmd_1"]
    assert store_mod.pending(theirs.load()) == []
    assert not store_mod.cancel(theirs.load(), "rmd_1")


def test_a_half_written_store_reads_as_empty_rather_than_crashing(tmp_path):
    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text("{not json", encoding="utf-8")

    assert store.load() == store_mod.empty()


def test_a_save_replaces_the_file_whole(tmp_path):
    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))
    with store.edit() as data:
        data["reminders"].append(_record())

    saved = json.loads(store.path.read_text(encoding="utf-8"))

    assert saved["version"] == store_mod.VERSION
    assert [record["id"] for record in saved["reminders"]] == ["rmd_1"]
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_due_lists_only_what_has_come_and_oldest_first(tmp_path):
    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))
    with store.edit() as data:
        data["reminders"] += [_record("rmd_later", "2026-12-20T11:00:00+00:00"),
                              _record("rmd_first", "2026-12-20T09:00:00+00:00"),
                              _record("rmd_future", "2026-12-21T09:00:00+00:00")]
        data["reminders"][-1]["status"] = store_mod.CANCELLED

    assert [record["id"] for record in store_mod.due(store.load(), NOW)] == ["rmd_first"]


def test_cancel_marks_the_reminder_and_a_second_cancel_is_a_miss(tmp_path):
    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))
    with store.edit() as data:
        data["reminders"].append(_record())

    with store.edit() as data:
        assert store_mod.cancel(data, "rmd_1") is True
    with store.edit() as data:
        assert store_mod.cancel(data, "rmd_1") is False

    assert store_mod.pending(store.load()) == []


def test_the_lock_is_a_file_beside_the_store(tmp_path):
    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))

    with store.edit() as data:
        data["reminders"].append(_record())

    assert store.path.with_suffix(".lock").is_file()


def test_another_process_cannot_write_the_store_at_the_same_time(tmp_path):
    """A gateway and a desktop backend both tick the stores; the lock file keeps them apart."""
    import subprocess
    import sys
    import textwrap
    import time

    store = store_mod.ReminderStore.for_scope(_scope(tmp_path))
    with store.edit() as data:
        data["reminders"].append(_record())

    holder = subprocess.Popen(
        [sys.executable, "-c", textwrap.dedent(f"""
            import sys, time
            sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
            from reminders.store import ReminderStore
            store = ReminderStore({str(store.path)!r})
            with store.locked():
                print("locked", flush=True)
                time.sleep(1.5)
        """)],
        stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        started = time.monotonic()
        with store.locked():
            waited = time.monotonic() - started
    finally:
        holder.wait(timeout=10)
        holder.stdout.close()

    assert waited >= 0.5, f"the second writer did not wait for the first ({waited:.2f}s)"
