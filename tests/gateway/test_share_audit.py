"""The audit trail he can read: who shared what with whom, and what was read."""

import pytest

from gateway import memory_files
from gateway.platforms.reply_context import assemble
from gateway.share_audit import FILE_NAME, ShareAudit
from gateway.share_command import handle_share
from gateway.sharing import SharingStore
from gateway.user_scope import OWNER


@pytest.fixture()
def notes_root(tmp_path):
    root = tmp_path / "memory"
    memory_files.write_note(root, "procedure", "report", title="Report",
                            body="The weekly report is written on Sunday.")
    return root


@pytest.fixture()
def store(tmp_path):
    return SharingStore(tmp_path / "owner-space")


@pytest.fixture()
def audit(tmp_path):
    return ShareAudit(tmp_path / "owner-space" / FILE_NAME)


def _share(store, root, audit, arg):
    return handle_share(arg, role=OWNER, source=None, memory_root=root, store=store,
                        chat_id="111", chat_type="dm", audit=audit, actor="111")


def test_a_grant_and_a_revoke_are_both_in_the_log(notes_root, store, audit):
    _share(store, notes_root, audit, "note report people 999")
    _share(store, notes_root, audit, "note report private")
    log = audit.render()
    assert "شاركت نوتة «report»" in log
    assert "سحبت نوتة «report»" in log


def test_a_read_of_something_shared_is_logged_with_who_read_it(notes_root, store, audit):
    _share(store, notes_root, audit, "note report people 999")
    turns = [{"role": "user", "form": "text", "text": "report"}]
    assemble(query="report", turns=turns, memory=notes_root, sharing=store,
             viewer_id="999", audit=audit)
    assemble(query="report", turns=turns, memory=notes_root, sharing=store,
             viewer_id="888", audit=audit)   # not the person it was shared with
    log = audit.render()
    assert "999 شافها" in log
    assert "888 ما شفهاش" in log


def test_a_private_note_nobody_shared_is_not_logged(notes_root, store, audit):
    assemble(query="report", turns=[{"role": "user", "form": "text", "text": "report"}],
             memory=notes_root, sharing=store, viewer_id="999", audit=audit)
    assert audit.tail() == []


def test_he_reads_the_log_from_chat(notes_root, store, audit):
    _share(store, notes_root, audit, "note report anyone")
    reply = _share(store, notes_root, audit, "log 5")
    assert "شاركت نوتة" in reply and "—" in reply


def test_the_log_is_empty_before_anything_happened(store, audit):
    assert audit.render() == "مفيش حاجة في السجل لسه."


def test_a_group_read_is_logged_with_the_group(notes_root, store, audit):
    _share(store, notes_root, audit, "note report group -100777")
    assemble(query="report", turns=[{"role": "user", "form": "text", "text": "report"}],
             memory=notes_root, sharing=store, viewer_id="999", group_id="-100777", audit=audit)
    assert "999 جوّه -100777 شافها" in audit.render()
