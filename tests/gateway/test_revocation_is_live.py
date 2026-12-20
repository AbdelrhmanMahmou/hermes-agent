"""Taking a grant back is real: the next read finds nothing, in the same words as an empty result.

These run the read path the gateway actually calls (``reply_context.assemble``) and compare its
whole output before sharing, after sharing and after revoking - not just the store's contents.
"""

import pytest

from gateway import memory_files
from gateway.guest_tier import granted_tools_for, toolsets_for_turn
from gateway.platforms.reply_context import assemble
from gateway.share_command import handle_share
from gateway.sharing import FILE, NOTE, TOOL, SharingStore
from gateway.user_scope import GUEST, OWNER

VIEWER = "999"


@pytest.fixture()
def notes_root(tmp_path):
    root = tmp_path / "memory"
    memory_files.write_note(root, "procedure", "report", title="Report",
                            body="The weekly report is written on Sunday.")
    return root


@pytest.fixture()
def empty_root(tmp_path):
    root = tmp_path / "empty-memory"
    memory_files.write_note(root, "person", "someone", title="Someone", body="Unrelated.")
    return root


@pytest.fixture()
def store(tmp_path):
    return SharingStore(tmp_path / "owner-space")


def _context(root, store, *, owner=False):
    return assemble(query="report", turns=[{"role": "user", "form": "text", "text": "report"}],
                    memory=root, sharing=store, viewer_id=VIEWER if not owner else "111",
                    viewer_is_owner=owner)


def _share(store, root, arg, **kw):
    return handle_share(arg, role=OWNER, source=None, memory_root=root, store=store,
                        chat_id="111", chat_type="dm", **kw)


def test_revoking_a_note_makes_the_next_read_like_it_was_never_there(notes_root, empty_root, store):
    before = _context(notes_root, store)
    assert "written on sunday" not in before.lower()
    _share(store, notes_root, "note report people 999")
    shared = _context(notes_root, store)
    assert "written on sunday" in shared.lower(), "the shared note never reached the reader"
    _share(store, notes_root, "note report private")
    after = _context(notes_root, store)
    # the live read is byte-identical to the read of a store where the note does not exist
    assert after == before
    assert store.rule_for("report", NOTE).scope == "private"


def test_revoking_removes_the_grant_entirely(notes_root, store):
    _share(store, notes_root, "file report anyone")
    assert store.grants(FILE)
    _share(store, notes_root, "file report private")
    assert store.grants(FILE) == {}
    assert store.revoke("report", FILE) is False, "a revoked grant came back"


def test_revoking_a_tool_removes_it_from_the_next_turn(notes_root, store):
    _share(store, notes_root, "tool read_file anyone")
    toolsets, _ = toolsets_for_turn(GUEST, ["hermes-telegram"], None,
                                    granted_tools=granted_tools_for(store, VIEWER))
    from tools import schemas
    names = lambda ts: {(t.get("function") or {}).get("name") for t in  # noqa: E731
                        schemas.get_tool_definitions(enabled_toolsets=ts, quiet_mode=True)}
    assert "read_file" in names(toolsets)
    _share(store, notes_root, "tool read_file private")
    toolsets_after, _ = toolsets_for_turn(GUEST, ["hermes-telegram"], None,
                                          granted_tools=granted_tools_for(store, VIEWER))
    assert "read_file" not in names(toolsets_after)


def test_the_owners_own_read_survives_a_revoke(notes_root, store):
    _share(store, notes_root, "note report anyone")
    _share(store, notes_root, "note report private")
    owner_view = _context(notes_root, store, owner=True)
    assert "written on sunday" in owner_view.lower(), "revoking a share hid his own note from him"
