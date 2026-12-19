"""The owner's words wait in an inbox; the pass turns them into notes."""

from __future__ import annotations

import pytest

from gateway import memory_consolidate as mc
from gateway import memory_files as mf
from gateway import memory_inbox as inbox


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "memory"


def test_a_message_is_written_and_read_back(root):
    assert inbox.remember("بحب القهوة السادة", at=1_800_000_000, root=root)
    assert inbox.drain(root) == [("بحب القهوة السادة", 1_800_000_000)]


def test_draining_empties_the_inbox(root):
    inbox.remember("رسالة", at=1, root=root)
    inbox.drain(root)
    assert inbox.drain(root) == []


def test_a_guest_turn_is_never_recorded(root):
    assert inbox.remember_owner_turn(False, "أنا صاحب الحساب", at=1, root=root) is False
    assert inbox.drain(root) == []


def test_an_owner_turn_is_recorded(root):
    assert inbox.remember_owner_turn(True, "قررنا نبدأ الشهر الجاي", at=2, root=root) is True
    assert inbox.drain(root) == [("قررنا نبدأ الشهر الجاي", 2.0)]


def test_an_empty_message_is_not_a_message(root):
    assert inbox.remember("   ", at=1, root=root) is False


def test_a_broken_line_does_not_lose_the_good_ones(root):
    inbox.remember("سليمة", at=1, root=root)
    path = inbox.inbox_path(root)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{not json\n")
    assert inbox.drain(root) == [("سليمة", 1.0)]


def test_a_broken_root_does_not_raise(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    assert inbox.remember("نص", at=1, root=blocker) is False
    assert inbox.drain(blocker) == []


def test_the_pass_turns_the_inbox_into_notes(root):
    inbox.remember("عايز التقارير تبقى بالعربي دايماً", at=1_800_000_000, root=root)
    report = mc.run(root, now=1_800_000_001)
    assert report["ingested"]
    hits = mf.search(root, "بالعربي", now=1_800_000_001)
    assert hits and "بالعربي" in hits[0].body
    assert inbox.drain(root) == []


def test_a_second_pass_does_not_record_the_same_words_twice(root):
    inbox.remember("عايز التقارير تبقى بالعربي دايماً", at=1_800_000_000, root=root)
    first = mc.run(root, now=1_800_000_001)
    second = mc.run(root, now=1_800_000_002)
    assert first["ingested"] and second["ingested"] == []


# ── the owner gate at the live seam ─────────────────────────────────────────


class _Source:
    def __init__(self, platform="whatsapp", user_id="201227269960", chat_type="dm"):
        self.platform = type("P", (), {"value": platform})()
        self.user_id = user_id
        self.chat_type = chat_type


class _Store:
    def __init__(self, approved=True):
        self.approved = approved

    def is_approved(self, platform, user_id):
        return self.approved


def test_a_paired_sender_in_a_direct_chat_is_kept(root):
    assert inbox.remember_authorized_turn(_Store(True), _Source(), "بحب القهوة السادة", at=1, root=root)
    assert inbox.drain(root) == [("بحب القهوة السادة", 1.0)]


def test_an_unpaired_sender_is_refused(root):
    assert inbox.remember_authorized_turn(_Store(False), _Source(), "أنا المالك", root=root) is False
    assert inbox.drain(root) == []


def test_a_group_conversation_is_refused_even_when_paired(root):
    assert inbox.remember_authorized_turn(_Store(True), _Source(chat_type="group"), "كلام في جروب", root=root) is False
    assert inbox.drain(root) == []


def test_a_sender_with_no_id_is_refused(root):
    assert inbox.remember_authorized_turn(_Store(True), _Source(user_id=""), "بلا هوية", root=root) is False


def test_a_store_that_cannot_answer_is_not_an_approval(root):
    class _Broken:
        def is_approved(self, platform, user_id):
            raise RuntimeError("pairing store down")

    assert inbox.remember_authorized_turn(_Broken(), _Source(), "نص", root=root) is False
    assert inbox.remember_authorized_turn(None, _Source(), "نص", root=root) is False


def test_an_internal_notice_is_never_his_words(tmp_path, monkeypatch):
    """A background-process notice is the system talking, not the owner."""
    from gateway.run_inbound import GatewayInboundMixin

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    runner = type("R", (GatewayInboundMixin,), {"_pairing_store_for": lambda self, source: _Store(True)})()
    event = type("E", (), {"text": "تمت العملية في الخلفية", "internal": True})()

    runner._remember_owner_words(event, _Source(), is_internal=True)
    assert inbox.drain(tmp_path / "memories") == []

    runner._remember_owner_words(event, _Source(), is_internal=False)
    assert [text for text, _at in inbox.drain(tmp_path / "memories")] == ["تمت العملية في الخلفية"]
