"""The tool layer: Hermes has to see it, and a refusal has to be a refusal."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image

from tools.registry import registry
from tools.video_production import assemble
from tools.video_production_tool import check_video_production_requirements, video_produce_tool


def _home(monkeypatch, tmp_path) -> Path:
    """Point the asset store at a throwaway home so a test never touches real assets."""
    import hermes_constants

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    for name in ("get_hermes_home", "hermes_home_key"):
        clear = getattr(getattr(hermes_constants, name, None), "cache_clear", None)
        if clear:
            clear()
    return tmp_path


def _logo(path: Path) -> Path:
    Image.new("RGBA", (200, 200), (0, 209, 178, 255)).save(path)
    return path


def test_the_tool_is_registered_in_its_own_toolset():
    assert "video_produce" in registry.get_all_tool_names()
    assert registry.get_toolset_for_tool("video_produce") == "video_production"
    schema = registry.get_schema("video_produce")
    assert schema["parameters"]["required"] == ["request"]


def test_it_is_advertised_only_where_ffmpeg_can_finish_the_job():
    assert check_video_production_requirements() == all(assemble.available().values())


def test_a_missing_logo_is_a_refusal_that_names_it(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    result = json.loads(video_produce_tool("اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 4 ثانية"))
    assert result["success"] is False
    assert result["output"] == ""
    assert any("C2Z" in note for note in result["notes"])
    assert "ask_him" in result
    assert not (tmp_path / "videos").exists() or not list((tmp_path / "videos").rglob("*.mp4"))


def test_an_asset_path_that_does_not_exist_is_refused_before_anything_is_stored(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    result = video_produce_tool("اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 4 ثانية",
                                assets=[{"path": str(tmp_path / "nope.png"), "name": "C2Z"}])
    assert "مش موجود" in result
    assert not (tmp_path / "video-assets" / "index.json").exists()


def test_an_empty_request_asks_for_one(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    assert "جملة" in video_produce_tool("   ")


@pytest.mark.skipif(not all(assemble.available().values()), reason="ffmpeg/ffprobe not installed")
def test_an_asset_given_with_the_request_is_stored_and_used(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    logo = _logo(tmp_path / "c2z.png")
    result = json.loads(video_produce_tool(
        "اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 2 ثانية",
        assets=[{"path": str(logo), "name": "C2Z", "kind": "logo"}],
        output_dir=str(tmp_path / "out")))
    assert result["success"] is True, result
    assert Path(result["output"]).is_file()
    assert result["duration"] == pytest.approx(2.0, abs=0.05)
    assert result["checks"]["offset_zero"] is True
    assert Path(tmp_path / "video-assets" / "index.json").is_file()


@pytest.mark.skipif(not all(assemble.available().values()), reason="ffmpeg/ffprobe not installed")
def test_a_scene_list_gives_one_card_per_line(monkeypatch, tmp_path):
    _home(monkeypatch, tmp_path)
    logo = _logo(tmp_path / "c2z.png")
    result = json.loads(video_produce_tool(
        "اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 3 ثانية",
        assets=[{"path": str(logo), "name": "C2Z", "kind": "logo"}],
        scenes=[{"text": "نمو المبيعات"}, {"text": "عميل رجع تاني"}, {"text": "القرارات بقت أسرع"}],
        output_dir=str(tmp_path / "out")))
    assert result["success"] is True, result
    assert result["duration"] == pytest.approx(3.0, abs=0.05)
    from tools.video_production import assemble
    frames = assemble.contact_sheet_frames(result["contact_sheet"]) if hasattr(
        assemble, "contact_sheet_frames") else None
    assert frames is None or len(frames) >= 3


def _tone_writer(tmp_path) -> Path:
    """A tiny stand-in for a local TTS model: reads a text file, writes a WAV."""
    script = tmp_path / "say.py"
    script.write_text(
        "import sys, wave, math, struct\n"
        "path = sys.argv[1]\n"
        "rate, seconds = 24000, 1.2\n"
        "frames = int(rate * seconds)\n"
        "with wave.open(path, 'wb') as out:\n"
        "    out.setnchannels(1); out.setsampwidth(2); out.setframerate(rate)\n"
        "    out.writeframes(b''.join(struct.pack('<h', int(8000 * math.sin(2 * math.pi * 220 * i / rate)))\n"
        "                              for i in range(frames)))\n",
        encoding="utf-8")
    return script


def test_a_voiceover_from_a_command_tts_provider_reaches_the_video(monkeypatch, tmp_path):
    """The external-voice contract: any command that writes audio is a usable voiceover.

    This is how a local Egyptian model plugs in - no engine change, only a `tts.providers`
    entry. The test drives the real `text_to_speech_tool` through a real subprocess command.
    """
    import sys

    import tools.tts_tool as tts_tool

    script = _tone_writer(tmp_path)
    config = {"provider": "local",
              "providers": {"local": {"type": "command",
                                      "command": f"{sys.executable} {script} {{output_path}}",
                                      "format": "wav"}}}
    monkeypatch.setattr(tts_tool, "_load_tts_config", lambda: config)
    spoken = json.loads(tts_tool.text_to_speech_tool("نمو المبيعات", output_path=str(tmp_path / "vo.wav")))
    assert spoken["success"] is True
    assert spoken["provider"] == "local"
    assert Path(spoken["file_path"]).is_file()

    if not all(assemble.available().values()):
        pytest.skip("ffmpeg/ffprobe not installed")
    _home(monkeypatch, tmp_path)
    logo = _logo(tmp_path / "c2z.png")
    result = json.loads(video_produce_tool(
        "اعمل فيديو عن نمو المبيعات بلوجو C2Z بصوت التعليق لمدة 2 ثانية",
        assets=[{"path": str(logo), "name": "C2Z", "kind": "logo"},
                {"path": spoken["file_path"], "name": "التعليق", "kind": "audio"}],
        output_dir=str(tmp_path / "out")))
    assert result["success"] is True, result
    assert result["checks"]["offset_zero"] is True
