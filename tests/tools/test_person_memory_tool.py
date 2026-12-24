"""The tool surface: the caller's own store, keyed by the sender, never by the model's words."""

import json
from types import SimpleNamespace

import pytest

from tools import person_memory_tool as tool
from tools.memory_people import PersonMemory


@pytest.fixture
def home(tmp_path, monkeypatch):
    original = PersonMemory.__init__

    def init(self, key, limit=2200, directory=None):
        original(self, key, limit, tmp_path)

    monkeypatch.setattr(PersonMemory, "__init__", init)
    return tmp_path


def _as(monkeypatch, platform, user_id):
    identity = SimpleNamespace(
        platform=platform, user_id=user_id, role="user", key=f"{platform}:{user_id}"
    )
    monkeypatch.setattr(
        tool, "scope_from_env", lambda: SimpleNamespace(identity=identity)
    )


def test_add_list_forget_round_trip(home, monkeypatch):
    _as(monkeypatch, "telegram", "42")
    assert (
        json.loads(tool.person_memory_tool("add", "prefers Arabic"))["success"] is True
    )
    listed = json.loads(tool.person_memory_tool("list"))
    assert listed["entries"] == ["prefers Arabic"] and listed["count"] == 1
    assert (
        json.loads(tool.person_memory_tool("forget", "prefers"))["removed"]
        == "prefers Arabic"
    )
    assert json.loads(tool.person_memory_tool("list"))["entries"] == []


def test_one_person_cannot_see_another(home, monkeypatch):
    _as(monkeypatch, "telegram", "42")
    tool.person_memory_tool("add", "ships on Fridays")
    _as(monkeypatch, "telegram", "43")
    assert json.loads(tool.person_memory_tool("list"))["entries"] == []
    _as(monkeypatch, "whatsapp", "42")
    assert json.loads(tool.person_memory_tool("list"))["entries"] == []


def test_an_unknown_action_and_an_empty_entry_are_refused(home, monkeypatch):
    _as(monkeypatch, "telegram", "42")
    assert "unknown action" in tool.person_memory_tool("remember", "x")
    assert "needs the entry" in tool.person_memory_tool("add", "  ")


def test_a_gateway_turn_with_no_identified_person_is_refused(home, monkeypatch):
    """No user id on a real platform means every such turn would share one "unknown" store, where
    one person reads what another wrote. Refusing is the only answer that cannot leak."""
    _as(monkeypatch, "telegram", "unknown")
    for action in ("list", "add", "forget"):
        payload = json.loads(tool.person_memory_tool(action, "likes tea"))
        assert "error" in payload, action
        assert "identif" in payload["error"].lower(), action
    assert not (home / "telegram-unknown.md").exists(), "nothing may be written for an unidentified turn"


def test_a_local_turn_with_no_platform_keeps_its_single_store(home, monkeypatch):
    """A CLI run has no gateway identity and only one person: that store stays usable."""
    _as(monkeypatch, "", "unknown")
    assert json.loads(tool.person_memory_tool("add", "ships on Fridays"))["success"] is True
    assert json.loads(tool.person_memory_tool("list"))["entries"] == ["ships on Fridays"]
