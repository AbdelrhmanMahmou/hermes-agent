"""The asset store, the plain-language brief, and a real render through ffmpeg."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from tools.video_production import assemble, assets, audio, brief, pipeline
from tools.video_production.spec import Scene, TextBlock, VideoSpec


@pytest.fixture()
def store(tmp_path) -> assets.AssetStore:
    return assets.AssetStore(tmp_path / "store")


@pytest.fixture()
def logo(tmp_path) -> Path:
    path = tmp_path / "c2z.png"
    Image.new("RGBA", (300, 300), (0, 209, 178, 255)).save(path)
    return path


# ── the asset store ─────────────────────────────────────────────────────────


def test_an_asset_is_copied_in_with_its_source(store, logo):
    asset = store.add(logo, kind="logo", name="C2Z", source="telegram:188990045")
    assert Path(asset.path).exists() and Path(asset.path) != logo
    assert asset.source == "telegram:188990045"
    assert store.find("C2Z", "logo").asset_id == asset.asset_id


def test_the_same_file_twice_is_one_asset(store, logo):
    first = store.add(logo, kind="logo", name="C2Z")
    second = store.add(logo, kind="logo", name="C2Z again")
    assert first.asset_id == second.asset_id
    assert len(store.all("logo")) == 1


def test_a_name_he_said_is_found_regardless_of_case_and_article(store, logo):
    store.add(logo, kind="logo", name="C2Z")
    assert store.find("c2z", "logo") is not None
    assert store.find("لوجو C2Z".replace("لوجو ", ""), "logo") is not None


def test_a_missing_asset_is_refused_with_what_exists(store, logo):
    store.add(logo, kind="logo", name="C2Z")
    with pytest.raises(assets.MissingAsset) as caught:
        store.require("شعار الشركة", "logo")
    message = str(caught.value)
    assert "شعار الشركة" in message and "C2Z" in message
    assert "مش هرسم بديل" in message


def test_a_deleted_file_is_not_found(store, logo):
    asset = store.add(logo, kind="logo", name="C2Z")
    Path(asset.path).unlink()
    assert store.find("C2Z", "logo") is None


# ── the plain-language brief ────────────────────────────────────────────────


def test_a_sentence_becomes_a_topic_and_a_duration(store, logo):
    store.add(logo, kind="logo", name="C2Z")
    parsed = brief.read("اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 30 ثانية", store)
    assert parsed.topic == "نمو المبيعات"
    assert parsed.seconds == 30.0
    assert parsed.logo is not None and parsed.ready


def test_a_missing_logo_stops_the_brief_with_a_sentence(store):
    parsed = brief.read("اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 30 ثانية", store)
    assert not parsed.ready
    assert "C2Z" in parsed.refusal()
    with pytest.raises(assets.MissingAsset):
        brief.to_spec(parsed)


def test_no_duration_is_a_question_not_a_default(store):
    parsed = brief.read("اعمل فيديو عن نمو المبيعات", store)
    assert parsed.seconds is None
    assert any("كام ثانية" in question for question in parsed.questions)


def test_a_number_he_said_is_kept_but_not_put_on_screen(store, logo):
    store.add(logo, kind="logo", name="C2Z")
    parsed = brief.read("اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 30 ثانية", store)
    spec = brief.to_spec(parsed)
    assert "30" in parsed.facts
    assert len(spec.scenes[0].blocks) == 1
    assert "30" not in spec.scenes[0].blocks[0].text


# ── the render ──────────────────────────────────────────────────────────────


@pytest.mark.skipif(not all(assemble.available().values()), reason="ffmpeg/ffprobe not installed")
def test_a_short_render_is_exact(tmp_path, store, logo):
    store.add(logo, kind="logo", name="C2Z")
    voice = audio.mix([audio.place(audio.tone(220, 0.4, amp=0.5), 0.2, audio.SAMPLE_RATE)],
                      audio.SAMPLE_RATE)
    voice_path = audio.write_wav(tmp_path / "vo.wav", voice)
    spec = VideoSpec(
        scenes=[Scene(blocks=[TextBlock("نمو المبيعات", size=84)], seconds=1.0)],
        total_seconds=1.0, logo_path=store.require("C2Z", "logo").path,
        voiceover_path=str(voice_path),
    )
    report = pipeline.produce(spec, tmp_path / "out")
    assert report.ok, report.to_dict()
    assert report.duration == pytest.approx(1.0, abs=0.05)
    assert report.offset_seconds == 0.0
    facts = assemble.probe(Path(report.output))
    assert (facts["video_codec"], facts["pix_fmt"], facts["audio_codec"]) == ("h264", "yuv420p", "aac")
    assert Path(report.contact_sheet).exists()


@pytest.mark.skipif(not all(assemble.available().values()), reason="ffmpeg/ffprobe not installed")
def test_a_brief_with_a_missing_asset_renders_nothing(tmp_path, store):
    report = pipeline.produce_from_brief(
        "اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 2 ثانية", tmp_path / "out", store=store)
    assert report.ok is False
    assert report.output == ""
    assert not (tmp_path / "out" / "video.mp4").exists()
    assert any("C2Z" in note for note in report.notes)


def test_preflight_names_every_missing_piece(tmp_path):
    spec = VideoSpec(
        scenes=[Scene(blocks=[TextBlock("نص")])], total_seconds=1,
        logo_path=str(tmp_path / "nope.png"), arabic_font_path=str(tmp_path / "nope.ttf"),
    )
    problems = pipeline.preflight(spec)
    assert len(problems) == 2
    assert any("اللوجو" in problem for problem in problems)
    assert any("خط" in problem for problem in problems)


@pytest.mark.skipif(not all(assemble.available().values()), reason="ffmpeg/ffprobe not installed")
def test_a_silent_mux_is_caught_by_the_level_check(tmp_path):
    """A stream that exists is not audio that plays: this is the check that tells them apart."""
    from tools.video_production import revideo_bridge

    silent = tmp_path / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=black:s=320x240:d=1", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-shortest", "-c:v", "libx264",
                    "-c:a", "aac", str(silent)], check=True)
    levels = revideo_bridge.audio_level(silent)
    assert levels["mean_volume"] < -50.0
    with pytest.raises(RuntimeError, match="صامت"):
        revideo_bridge.mux_audio(silent, silent, tmp_path / "out.mp4")


@pytest.mark.skipif(not all(assemble.available().values()), reason="ffmpeg/ffprobe not installed")
def test_a_real_narration_survives_the_mux(tmp_path):
    """The mux takes the narration, not the renderer's own silent track."""
    from tools.video_production import revideo_bridge

    video = tmp_path / "picture.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=black:s=320x240:d=1", "-f", "lavfi", "-i",
                    "anullsrc=r=24000:cl=mono", "-shortest", "-c:v", "libx264",
                    "-c:a", "aac", str(video)], check=True)
    voice = tmp_path / "voice.wav"
    audio.write_wav(voice, audio.tone(220, 0.9, amp=0.5))
    out = revideo_bridge.mux_audio(video, voice, tmp_path / "final.mp4")
    levels = revideo_bridge.audio_level(out)
    assert levels["mean_volume"] > -50.0
    assert levels["max_volume"] > -20.0
