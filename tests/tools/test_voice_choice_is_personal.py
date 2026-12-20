"""A voice chosen in chat is stored in the speaker's own file, not the install config."""

import json

from tools.voice_tool import _save_voice_choice


def test_scenario_choice_goes_to_the_speakers_file(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_SESSION_PLATFORM", "telegram")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    _save_voice_choice("alarm", "ar-EG-SalmaNeural")
    from tools.tts_tool import _voice_override_path
    stored = json.loads(_voice_override_path().read_text(encoding="utf-8"))
    assert stored["scenarios"]["alarm"]["voice"] == "ar-EG-SalmaNeural"


def test_default_choice_is_kept_per_speaker(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "222")
    _save_voice_choice("default", "ar-EG-ShakirNeural")
    from tools.tts_tool import _merge_voice_override, _voice_override_path
    stored = json.loads(_voice_override_path().read_text(encoding="utf-8"))
    assert stored["edge"]["voice"] == "ar-EG-ShakirNeural"
    assert _merge_voice_override({"edge": {"voice": "x"}})["edge"]["voice"] == "ar-EG-ShakirNeural"
