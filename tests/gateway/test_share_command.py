"""Marking a note shareable from chat, and the group/personal line holding.

These run the command itself and then the real read path (``recall_memory``), so what is asserted
is what the person would actually be shown.
"""

import pytest

from gateway import memory_files
from gateway.platforms.reply_context import recall_memory
from gateway.share_command import NOTHING_THERE, handle_share
from gateway.sharing import SharingStore, may_disclose
from gateway.user_scope import GUEST, OWNER

GROUP_ID = "-100777"


@pytest.fixture()
def notes_root(tmp_path):
    root = tmp_path / "memory"
    memory_files.write_note(root, "procedure", "prayer-times", title="Prayer times",
                            body="The times are computed locally for his city.")
    memory_files.write_note(root, "person", "lavinia", title="Lavinia",
                            body="A friend; times are compared on WhatsApp.")
    return root


@pytest.fixture()
def store(tmp_path):
    return SharingStore(tmp_path / "owner-space")


def _share(store, root, arg, *, role=OWNER, chat_id="111", chat_type="dm"):
    return handle_share(arg, role=role, source=None, memory_root=root, store=store,
                        chat_id=chat_id, chat_type=chat_type)


def test_sharing_with_anyone_reaches_a_stranger(notes_root, store):
    reply = _share(store, notes_root, "prayer times anyone")
    assert "بقت متاحة" in reply
    rule = store.rule_for("prayer-times")
    assert may_disclose(rule, "999")


def test_sharing_with_named_people_reaches_only_them(notes_root, store):
    _share(store, notes_root, "prayer times people 111,222")
    rule = store.rule_for("prayer-times")
    assert may_disclose(rule, "111") and may_disclose(rule, "222")
    assert not may_disclose(rule, "333")


def test_a_group_share_is_never_a_personal_share(notes_root, store):
    _share(store, notes_root, "prayer times group", chat_id=GROUP_ID, chat_type="group")
    rule = store.rule_for("prayer-times")
    assert may_disclose(rule, "111", group_id=GROUP_ID)
    # the same person, asking in a DM: the group allowance is not theirs
    assert not may_disclose(rule, "111", group_id=None)


def test_a_group_id_can_be_named_from_a_direct_message(notes_root, store):
    reply = _share(store, notes_root, f"prayer times group {GROUP_ID}", chat_type="dm")
    assert "بقت متاحة" in reply
    assert may_disclose(store.rule_for("prayer-times"), "111", group_id=GROUP_ID)


def test_private_and_unshare_take_it_back(notes_root, store):
    _share(store, notes_root, "prayer times anyone")
    assert may_disclose(store.rule_for("prayer-times"), "999")
    reply = _share(store, notes_root, "prayer times private")
    assert "رجعت خاصة" in reply
    assert not may_disclose(store.rule_for("prayer-times"), "999")
    _share(store, notes_root, "prayer times anyone")
    _share(store, notes_root, "prayer times private")
    assert not may_disclose(store.rule_for("prayer-times"), "999")


def test_only_the_owner_can_share(notes_root, store):
    reply = _share(store, notes_root, "prayer times anyone", role=GUEST)
    assert reply == "الأمر ده للمالك بس."
    assert not may_disclose(store.rule_for("prayer-times"), "999")


def test_a_name_that_matches_nothing_reads_like_an_empty_result(notes_root, store):
    assert _share(store, notes_root, "the thing that is not there anyone") == NOTHING_THERE
    assert store.rule_for("the-thing-that-is-not-there").scope == "private"


def test_an_ambiguous_name_changes_nothing(notes_root, store):
    reply = _share(store, notes_root, "times anyone")
    assert "أكتر من حاجة" in reply
    assert store.rule_for("prayer-times").scope == "private"


def test_no_audience_shows_the_usage(notes_root, store):
    assert _share(store, notes_root, "prayer times").startswith("استخدم:")
    assert store.rule_for("prayer-times").scope == "private"


def test_the_read_path_shows_a_shared_note_and_hides_a_private_one(notes_root, store):
    query = "prayer times"
    # private: a guest reading gets the same nothing an empty store gives
    assert recall_memory(query, root=notes_root, sharing=store, viewer_id="999") == []
    _share(store, notes_root, "prayer times anyone")
    shown = recall_memory(query, root=notes_root, sharing=store, viewer_id="999")
    assert shown and "prayer-times" in shown[0]


def test_the_read_path_keeps_a_group_share_inside_the_group(notes_root, store):
    _share(store, notes_root, "prayer times group", chat_id=GROUP_ID, chat_type="group")
    inside = recall_memory("prayer times", root=notes_root, sharing=store, viewer_id="111",
                           group_id=GROUP_ID)
    outside = recall_memory("prayer times", root=notes_root, sharing=store, viewer_id="111",
                            group_id=None)
    assert inside and outside == []


def test_an_unshared_note_is_invisible_even_next_to_a_shared_one(notes_root, store):
    _share(store, notes_root, "prayer times anyone")
    shown = "\n".join(recall_memory("Lavinia", root=notes_root, sharing=store, viewer_id="999"))
    assert "lavinia" not in shown, "a note nobody shared reached the asker"
