"""One person's voice settings must not become everyone's."""

import json

from tools import tts_tool


def test_speaker_override_layers_over_the_install_default(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_SESSION_PLATFORM", "telegram")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    path = tts_tool._voice_override_path()
    assert path is not None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"edge": {"voice": "ar-EG-SalmaNeural"}}), encoding="utf-8")
    merged = tts_tool._merge_voice_override({"edge": {"voice": "ar-EG-ShakirNeural", "rate": "1.0"}})
    assert merged["edge"]["voice"] == "ar-EG-SalmaNeural"
    assert merged["edge"]["rate"] == "1.0"


def test_another_speaker_keeps_the_default(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "111")
    path = tts_tool._voice_override_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"edge": {"voice": "ar-EG-SalmaNeural"}}), encoding="utf-8")
    monkeypatch.setenv("HERMES_SESSION_USER_ID", "222")
    merged = tts_tool._merge_voice_override({"edge": {"voice": "ar-EG-ShakirNeural"}})
    assert merged["edge"]["voice"] == "ar-EG-ShakirNeural"


def test_no_identity_means_no_override():
    assert tts_tool._merge_voice_override({"a": 1}) == {"a": 1}
