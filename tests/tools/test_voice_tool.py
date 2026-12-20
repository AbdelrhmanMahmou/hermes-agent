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
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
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
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    monkeypatch.setattr(tool, "command_voices", lambda: {"masry": "edge-tts ..."})
    monkeypatch.setattr("tools.tts_tool._load_tts_config",
                        lambda: {"provider": "masry", "edge": {"voice": "ar-EG-ShakirNeural"}})
    result = json.loads(tool.voice_tool("current"))
    assert result["engine"] == "masry"
    assert result["command_voices"] == ["masry"]


def test_an_engine_that_refuses_to_speak_is_reported_not_raised(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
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


def test_the_fallback_is_named_in_the_result(monkeypatch, tmp_path):
    """A fallback engine must never be silent: he has to know which voice he heard."""
    model = tmp_path / "ar_JO-kareem-medium.onnx"
    model.write_bytes(b"not a real model")
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr(tool, "piper_voices", lambda: {"ar_JO-kareem-medium": str(model)})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})

    def failing(**kwargs):
        raise RuntimeError("NoAudioReceived")

    monkeypatch.setattr("tools.tts_tool.text_to_speech_tool", failing)
    monkeypatch.setattr(tool, "speak_with_piper", lambda model, text, out, speed=1.0: out.write_bytes(b"x") or out)
    monkeypatch.setattr(tool, "audio_is_audible", lambda path: True)
    result = json.loads(tool.voice_tool("audition", voice="ar-EG-ShakirNeural", text="أهلاً"))
    assert result["success"] is True
    assert result["fallback"] is True
    assert result["engine"] == "piper"
    assert "NoAudioReceived" in result["primary_failure"]
    assert "MIT" in result["licence"]


def test_no_fallback_and_no_voice_is_a_plain_refusal(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    monkeypatch.setattr("tools.tts_tool.text_to_speech_tool",
                        lambda **kw: (_ for _ in ()).throw(RuntimeError("down")))
    result = tool.voice_tool("audition", voice="ar-EG-ShakirNeural", text="أهلاً")
    assert "مفيش صوت محلي" in result
    assert "صامت" in result


def test_a_silent_file_from_the_primary_engine_is_not_success(monkeypatch, tmp_path):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    silent = tmp_path / "silent.wav"
    silent.write_bytes(b"x")
    monkeypatch.setattr("tools.tts_tool.text_to_speech_tool",
                        lambda **kw: json.dumps({"success": True, "file_path": str(silent), "provider": "edge"}))
    monkeypatch.setattr(tool, "audio_is_audible", lambda path: False)
    result = tool.voice_tool("audition", voice="ar-EG-ShakirNeural", text="أهلاً")
    assert "صامت" in result or "مفيش صوت محلي" in result


def test_search_finds_an_egyptian_voice_by_the_arabic_word(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    result = json.loads(tool.voice_tool("search", query="مصري"))
    assert result["installed_matches"] == ["ar-EG-ShakirNeural", "ar-EG-SalmaNeural"]


def test_search_with_nothing_matching_says_so_instead_of_inventing(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    assert "مش هخترع" in tool.voice_tool("search", query="klingon")


def test_set_with_preview_speaks_first_and_saves_nothing(monkeypatch, tmp_path):
    """A preview is a preview: it speaks, it says what would be saved, and it saves nothing."""
    saved = {}
    sample = tmp_path / "sample.wav"
    sample.write_bytes(b"x")
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    monkeypatch.setattr(tool, "audio_is_audible", lambda path: True)
    monkeypatch.setattr("tools.tts_tool._load_tts_config", lambda: {})
    monkeypatch.setattr("tools.tts_tool.text_to_speech_tool",
                        lambda **kw: json.dumps({"success": True, "file_path": str(sample),
                                                 "provider": "edge"}))
    monkeypatch.setattr("hermes_cli.config.save_config", lambda config, **kw: saved.update(config))
    result = json.loads(tool.voice_tool("set", voice="ar-EG-SalmaNeural", preview=True,
                                        scope="narration"))
    assert result["saved"] is False
    assert result["pending"] == {"voice": "ar-EG-SalmaNeural", "scope": "narration"}
    assert result["preview"]["success"] is True
    assert saved == {}          # nothing was written


def test_a_default_voice_that_is_no_longer_installed_is_flagged(monkeypatch):
    """A default that disappeared fails exactly when he needs it; say so before it does."""
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config",
                        lambda: {"edge": {"voice": "ar-EG-GoneNeural"}})
    result = json.loads(tool.voice_tool("current"))
    assert result["default_installed"] is False
    assert "مش متنصّب" in result["warning"]


def test_an_installed_default_is_not_flagged(monkeypatch):
    monkeypatch.setattr(tool, "edge_voices", lambda prefix="": INSTALLED)
    monkeypatch.setattr(tool, "piper_voices", lambda: {})
    monkeypatch.setattr(tool, "command_voices", lambda: {})
    monkeypatch.setattr("tools.tts_tool._load_tts_config",
                        lambda: {"edge": {"voice": "ar-EG-ShakirNeural"}})
    result = json.loads(tool.voice_tool("current"))
    assert result["default_installed"] is True
    assert "warning" not in result
