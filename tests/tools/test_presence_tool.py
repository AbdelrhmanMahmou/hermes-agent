"""The check-in is his own setting, turned on and off from the chat."""

import json

from tools.presence_tool import presence_tool


def test_enable_then_status_then_disable(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_PRESENCE_DIR", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_PLATFORM", "telegram")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    monkeypatch.setenv("HERMES_SESSION_CHAT_ID", "chat-1")
    assert json.loads(presence_tool("status"))["enabled"] is False
    assert json.loads(presence_tool("enable"))["enabled"] is True
    assert json.loads(presence_tool("status"))["enabled"] is True
    assert json.loads(presence_tool("disable"))["enabled"] is False


def test_two_people_have_separate_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_PRESENCE_DIR", str(tmp_path))
    monkeypatch.setenv("HERMES_SESSION_PLATFORM", "telegram")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    presence_tool("enable")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "222")
    assert json.loads(presence_tool("status"))["enabled"] is False


def test_no_identity_means_no_personal_change(monkeypatch):
    monkeypatch.delenv("HERMES_SESSION_USER_ID", raising=False)
    monkeypatch.setenv("HERMES_SESSION_PLATFORM", "")
    assert "error" in json.loads(presence_tool("enable"))
