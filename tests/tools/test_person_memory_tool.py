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
