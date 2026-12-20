"""The same person on Telegram and WhatsApp is one identity with one set of grants."""

import pytest

from gateway import memory_files
from gateway.guest_tier import granted_tools_for, toolsets_for_turn
from gateway.people import FILE_NAME, PeopleRegistry, canonical_viewer
from gateway.platforms.reply_context import assemble
from gateway.share_audit import ShareAudit
from gateway.share_command import handle_share
from gateway.sharing import NOTE, TOOL, SharingStore
from gateway.user_scope import GUEST, OWNER

TG, WA = "telegram:111", "whatsapp:222"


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
def registry(tmp_path):
    return PeopleRegistry(tmp_path / "owner-space" / FILE_NAME)


def _share(store, root, registry, arg):
    return handle_share(arg, role=OWNER, source=None, memory_root=root, store=store,
                        chat_id="111", chat_type="dm", registry=registry,
                        audit=ShareAudit(root.parent / "audit.jsonl"), actor="111")


def test_a_name_is_linked_to_its_handles(store, notes_root, registry):
    reply = _share(store, notes_root, registry, f"link lavinia {TG} {WA}")
    assert "telegram:111" in reply and "whatsapp:222" in reply
    assert registry.person_for("telegram", "111") == "lavinia"
    assert registry.person_for("whatsapp", "222") == "lavinia"
    assert registry.person_for("telegram", "999") is None


def test_a_grant_to_the_name_works_from_both_platforms(store, notes_root, registry):
    _share(store, notes_root, registry, f"link lavinia {TG} {WA}")
    _share(store, notes_root, registry, "note report people lavinia")
    assert store.rule_for("report", NOTE).people == frozenset({"lavinia"})
    turns = [{"role": "user", "form": "text", "text": "report"}]
    for platform, user in (("telegram", "111"), ("whatsapp", "222")):
        viewer = canonical_viewer(platform, user, registry)
        shown = assemble(query="report", turns=turns, memory=notes_root, sharing=store,
                         viewer_id=viewer)
        assert "written on sunday" in shown.lower(), f"{platform} did not get the shared note"
    other = canonical_viewer("telegram", "999", registry)
    hidden = assemble(query="report", turns=turns, memory=notes_root, sharing=store,
                      viewer_id=other)
    assert "written on sunday" not in hidden.lower()


def test_a_grant_by_raw_handle_is_stored_as_the_person(store, notes_root, registry):
    _share(store, notes_root, registry, f"link lavinia {TG} {WA}")
    _share(store, notes_root, registry, "note report people telegram:111")
    assert store.rule_for("report", NOTE).people == frozenset({"lavinia"})


def test_a_tool_grant_follows_the_person_across_platforms(store, notes_root, registry):
    _share(store, notes_root, registry, f"link lavinia {TG} {WA}")
    _share(store, notes_root, registry, "tool read_file people lavinia")
    for platform, user in (("telegram", "111"), ("whatsapp", "222")):
        viewer = canonical_viewer(platform, user, registry)
        assert granted_tools_for(store, viewer) == ["read_file"]
    assert granted_tools_for(store, canonical_viewer("telegram", "999", registry)) == []


def test_an_unlinked_handle_gains_nothing_from_someone_elses_link(store, notes_root, registry):
    _share(store, notes_root, registry, f"link lavinia {TG}")
    _share(store, notes_root, registry, "note report people lavinia")
    stranger = canonical_viewer("telegram", "999", registry)
    assert stranger == "999"
    assert assemble(query="report", turns=[{"role": "user", "form": "text", "text": "report"}],
                    memory=notes_root, sharing=store, viewer_id=stranger).find("written") == -1


def test_linking_a_handle_away_from_someone_else_moves_it(store, notes_root, registry):
    _share(store, notes_root, registry, "link other telegram:111")
    _share(store, notes_root, registry, f"link lavinia {TG}")
    assert registry.person_for("telegram", "111") == "lavinia"
    assert registry.handles_for("other") == []


def test_the_people_list_shows_who_is_linked(store, notes_root, registry):
    _share(store, notes_root, registry, f"link lavinia {TG} {WA}")
    listing = _share(store, notes_root, registry, "people")
    assert "lavinia" in listing and "whatsapp:222" in listing
