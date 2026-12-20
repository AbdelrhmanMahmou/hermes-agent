"""The voice tool: only installed voices, and nothing invented."""

from __future__ import annotations

import json

import pytest

from tools import voice_tool as tool
from tools.registry import registry

INSTALLED = ["ar-EG-ShakirNeural", "ar-EG-SalmaNeural", "en-US-AriaNeural"]


def test_the_tool_is_registered():
    assert "voice" in registry.get_all_tool_names()
    assert registry.get_toolset_for_tool("voice") == "voice"
    assert registry.get_schema("voice")["parameters"]["required"] == ["action"]


def test_list_shows_only_installed_arabic_voices(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {"provider": "edge"})
    result = json.loads(tool.voice_tool("list"))
    assert result["arabic_voices"] == ["ar-EG-ShakirNeural", "ar-EG-SalmaNeural"]


def test_a_voice_that_is_not_installed_is_refused_with_the_near_ones(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    result = tool.voice_tool("use", voice="ar-EG-MohamedNeural", text="أهلاً")
    assert "مش متنصّب" in result
    assert "ar-EG-ShakirNeural" in result


def test_set_refuses_a_voice_that_is_not_installed(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    assert "مش متنصّب" in tool.voice_tool("set", voice="ar-XX-NopeNeural")


def test_audition_needs_text(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    assert "الجملة" in tool.voice_tool("audition", voice="ar-EG-ShakirNeural")


def test_current_reports_the_engine_and_the_command_voices(monkeypatch):
    monkeypatch.setattr(tool, "command_voices", lambda: {"masry": "edge-tts ..."})
    monkeypatch.setattr("tools.tts_tool._load_tts_config",
                        lambda: {"provider": "masry", "edge": {"voice": "ar-EG-ShakirNeural"}})
    result = json.loads(tool.voice_tool("current"))
    assert result["engine"] == "masry"
    assert result["command_voices"] == ["masry"]


def test_an_engine_that_refuses_to_speak_is_reported_not_raised(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})

    def boom(**kwargs):
        raise RuntimeError("NoAudioReceived")

    monkeypatch.setattr("tools.tts_tool.text_to_speech_tool", boom)
    result = tool.voice_tool("audition", voice="ar-EG-ShakirNeural", text="أهلاً")
    assert "مردّش صوت" in result and "NoAudioReceived" in result


def test_a_scenario_voice_is_read_back_from_the_config(monkeypatch):
    monkeypatch.setattr("tools.tts_tool._load_tts_config",
                        lambda: {"scenarios": {"narration": {"voice": "ar-EG-ShakirNeural"}}})
    assert tool.voice_for("narration") == "ar-EG-ShakirNeural"
    assert tool.voice_for("chat") is None      # no guess: the engine default covers it


def test_set_writes_a_scenario_not_the_global_default(monkeypatch):
    saved = {}
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    monkeypatch.setattr("hermes_cli.config.load_config", lambda: {"tts": {}})
    monkeypatch.setattr("hermes_cli.config.save_config",
                        lambda config, **kw: saved.update(config) or None)
    result = json.loads(tool.voice_tool("set", voice="ar-EG-SalmaNeural", scope="narration"))
    assert result["scope"] == "narration"
    assert saved["tts"]["scenarios"]["narration"]["voice"] == "ar-EG-SalmaNeural"
    assert "voice" not in saved["tts"].get("edge", {})
