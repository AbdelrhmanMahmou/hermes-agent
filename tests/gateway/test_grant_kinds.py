"""A grant names one kind of thing, and one kind never implies another.

Notes, files, folders and tools are four different grants. These run the command, the store, the
read path and the real tool-definition builder.
"""

import pytest

from gateway import memory_files
from gateway.guest_tier import granted_tools_for, toolsets_for_turn
from gateway.platforms.reply_context import recall_memory
from gateway.share_command import NOTHING_THERE, handle_share
from gateway.sharing import (
    ANYONE, FILE, FOLDER, GROUP, NOTE, PRIVATE, TOOL, SharingStore, may_disclose,
)
from gateway.user_scope import GUEST, OWNER

GROUP_ID = "-100777"


@pytest.fixture()
def notes_root(tmp_path):
    root = tmp_path / "memory"
    memory_files.write_note(root, "procedure", "report", title="Report",
                            body="The weekly report is written on Sunday.")
    return root


@pytest.fixture()
def store(tmp_path):
    return SharingStore(tmp_path / "owner-space")


def _share(store, root, arg, *, role=OWNER, chat_id="111", chat_type="dm"):
    return handle_share(arg, role=role, source=None, memory_root=root, store=store,
                        chat_id=chat_id, chat_type=chat_type)


def test_a_file_grant_is_not_a_note_grant(store, notes_root):
    _share(store, notes_root, "file report anyone")
    assert may_disclose(store.rule_for("report", FILE), "999")
    assert not may_disclose(store.rule_for("report", NOTE), "999")
    assert store.rule_for("report", NOTE).scope == PRIVATE


def test_a_note_grant_is_not_a_file_grant(store, notes_root):
    _share(store, notes_root, "note report anyone")
    assert may_disclose(store.rule_for("report", NOTE), "999")
    assert not may_disclose(store.rule_for("report", FILE), "999")


def test_a_folder_grant_does_not_grant_the_notes_inside_it(store, notes_root):
    _share(store, notes_root, "folder work anyone")
    assert may_disclose(store.rule_for("work", FOLDER), "999")
    assert not may_disclose(store.rule_for("report", NOTE), "999")
    assert recall_memory("report", root=notes_root, sharing=store, viewer_id="999") == []


def test_a_tool_grant_is_one_tool_not_a_toolset(store, notes_root):
    _share(store, notes_root, "tool read_file anyone")
    assert granted_tools_for(store, "999") == ["read_file"]
    toolsets, _ = toolsets_for_turn(GUEST, ["hermes-telegram"], None,
                                    granted_tools=granted_tools_for(store, "999"))
    from tools import schemas
    names = {(t.get("function") or {}).get("name") for t in
             schemas.get_tool_definitions(enabled_toolsets=toolsets, quiet_mode=True)}
    assert "read_file" in names, "the granted tool did not reach the turn"
    assert "write_file" not in names and "patch" not in names, "a tool grant widened to its toolset"
    assert "terminal" not in names


def test_a_tool_that_does_not_exist_is_not_granted(store, notes_root):
    assert _share(store, notes_root, "tool no_such_tool anyone") == NOTHING_THERE
    assert store.grants(TOOL) == {}


def test_a_group_grant_stays_a_group_grant_for_a_tool(store, notes_root):
    _share(store, notes_root, "tool read_file group", chat_id=GROUP_ID, chat_type="group")
    rule = store.rule_for("read_file", TOOL)
    assert rule.scope == GROUP
    assert may_disclose(rule, "111", group_id=GROUP_ID)
    assert not may_disclose(rule, "111", group_id=None)
    # a group grant is not a personal one, so it grants nothing in a DM
    assert granted_tools_for(store, "111") == []


def test_the_owner_still_reads_his_own_private_notes(store, notes_root):
    shown = recall_memory("report", root=notes_root, sharing=store, viewer_id="111",
                          viewer_is_owner=True)
    assert shown and "report" in shown[0]


def test_a_guest_read_is_judged_by_the_owners_grants(store, notes_root):
    assert recall_memory("report", root=notes_root, sharing=store, viewer_id="999") == []
    _share(store, notes_root, "note report people 999")
    shown = recall_memory("report", root=notes_root, sharing=store, viewer_id="999")
    assert shown and "report" in shown[0]
    # somebody else still sees nothing, in the same words
    assert recall_memory("report", root=notes_root, sharing=store, viewer_id="888") == []


def test_an_old_note_rule_still_reads_as_a_note(tmp_path):
    store = SharingStore(tmp_path / "space")
    store.root.mkdir(parents=True, exist_ok=True)
    store.path.write_text('{"old-note": {"scope": "anyone", "people": [], "groups": []}}',
                          encoding="utf-8")
    assert may_disclose(store.rule_for("old-note", NOTE), "999")
    assert store.rule_for("old-note", FILE).scope == PRIVATE
    assert "old-note" in store.grants(NOTE)
