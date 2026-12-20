"""Frames, text, audio and sync: the parts that must be exact before a render means anything."""

from __future__ import annotations

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tools.video_production import assets, audio, brief, fonts, frames, sync, text
from tools.video_production.spec import Palette, Scene, TextBlock, VideoSpec


# ── text ────────────────────────────────────────────────────────────────────


def test_runs_split_by_script_and_keep_the_spaces():
    runs = fonts.runs("مرحبا Hermes بالعالم")
    assert [script for script, _ in runs] == ["arabic", "latin", "arabic"]
    assert "".join(chunk for _, chunk in runs) == "مرحبا Hermes بالعالم"


def test_a_latin_line_is_left_alone_by_shaping():
    assert text.shape("Hermes Agent") == "Hermes Agent"


def test_an_arabic_line_shapes_without_raising():
    shaped = text.shape("مرحبا بيك")
    assert shaped and shaped != "مرحبا بيك" or text.raqm_available()


def test_measure_and_draw_agree_on_the_width():
    image = Image.new("RGB", (800, 200), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    width, height = text.measure(draw, "نمو المبيعات", 48)
    assert width > 0 and height > 0
    drawn = text.draw_line(draw, "نمو المبيعات", xy=(0, 0), size=48)
    assert drawn.width == width


def test_a_right_aligned_line_ends_at_the_anchor():
    image = Image.new("RGB", (800, 200), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    width, _ = text.measure(draw, "نص عربي", 40)
    text.draw_line(draw, "نص عربي", xy=(0, 0), size=40, anchor_right=True, align_right_at=700)
    pixels = np.asarray(image.convert("L"))
    lit = np.where(pixels.max(axis=0) > 40)[0]
    assert lit.size > 0
    assert abs(int(lit.max()) - 700) <= 4
    assert abs(int(lit.max()) - int(lit.min()) - width) <= 6


def test_wrap_splits_a_long_line_and_keeps_every_word():
    image = Image.new("RGB", (400, 200), (0, 0, 0))
    draw = ImageDraw.Draw(image)
    lines = text.wrap(draw, "نمو المبيعات في الربع الأول من السنة", size=40, max_width=260)
    assert len(lines) > 1
    assert " ".join(lines) == "نمو المبيعات في الربع الأول من السنة"


# ── frames ──────────────────────────────────────────────────────────────────


def _spec(**kwargs) -> VideoSpec:
    scene = Scene(blocks=[TextBlock("نمو المبيعات", size=84)], seconds=1.0)
    return VideoSpec(scenes=[scene], total_seconds=1.0, **kwargs)


def test_a_frame_is_the_declared_size():
    assert frames.render_frame(_spec(), 3).size == (1080, 1920)


def test_the_same_frame_renders_identically():
    first = np.asarray(frames.render_frame(_spec(), 7))
    second = np.asarray(frames.render_frame(_spec(), 7))
    assert np.array_equal(first, second)


def test_a_logo_changes_the_pixels_where_it_is_pasted(tmp_path):
    logo = tmp_path / "logo.png"
    Image.new("RGBA", (200, 200), (255, 0, 0, 255)).save(logo)
    plain = np.asarray(frames.render_frame(_spec(), 0))
    with_logo = np.asarray(frames.render_frame(_spec(logo_path=str(logo)), 0))
    assert np.array_equal(plain[:260, :260], with_logo[:260, :260]) is False


def test_a_missing_logo_file_is_ignored_rather_than_crashing(tmp_path):
    image = frames.render_frame(_spec(logo_path=str(tmp_path / "nope.png")), 0)
    assert image.size == (1080, 1920)


def test_the_sequence_writes_one_png_per_frame(tmp_path):
    spec = _spec()
    paths = frames.render_sequence(spec, tmp_path / "frames")
    assert len(paths) == spec.total_frames == 30
    assert all(path.exists() for path in paths)


def test_scene_frames_add_up_to_the_body(tmp_path):
    spec = VideoSpec(scenes=[Scene(seconds=1), Scene(seconds=2), Scene(seconds=1)], total_seconds=4)
    counts = spec.scene_frames()
    assert sum(counts) == spec.body_frames
    assert counts[1] > counts[0]


# ── audio ───────────────────────────────────────────────────────────────────


def test_a_tone_is_the_right_length_and_never_clips():
    samples = audio.tone(440, 0.5, amp=0.5)
    assert len(samples) == pytest.approx(audio.SAMPLE_RATE * 0.5, rel=0.01)
    assert float(np.max(np.abs(samples))) <= 1.0


def test_a_wav_round_trips(tmp_path):
    samples = audio.tone(220, 0.25, amp=0.3)
    path = audio.write_wav(tmp_path / "roundtrip.wav", samples)
    read, rate = audio.read_wav(path)
    assert rate == audio.SAMPLE_RATE
    assert len(read) == len(samples)


def test_resampling_keeps_the_duration():
    samples = audio.tone(200, 0.4)
    resampled = audio.resample(samples, audio.SAMPLE_RATE, 16_000)
    assert len(resampled) == pytest.approx(16_000 * 0.4, rel=0.02)


def test_pad_or_trim_hits_the_exact_length():
    assert len(audio.pad_or_trim(audio.tone(200, 0.1), 1.0)) == audio.SAMPLE_RATE


def test_onsets_find_the_bursts_and_not_the_silence():
    rate = audio.SAMPLE_RATE
    track = audio.mix([
        audio.place(audio.tone(220, 0.3, amp=0.6), 0.5, rate * 3),
        audio.place(audio.tone(240, 0.3, amp=0.6), 1.8, rate * 3),
    ], rate * 3)
    found = audio.onsets(track, rate)
    assert len(found) == 2
    assert abs(found[0] - 0.5) < 0.1 and abs(found[1] - 1.8) < 0.1


# ── sync ────────────────────────────────────────────────────────────────────


def test_alignment_pulls_a_boundary_onto_a_near_onset():
    assert sync.align([0.0, 3.0], [0.1, 2.85]) == pytest.approx([0.1, 2.85])


def test_alignment_keeps_the_script_when_no_onset_is_close():
    assert sync.align([0.0, 3.0], [2.0]) == pytest.approx([0.0, 3.0])


def test_alignment_is_monotonic():
    mapped = sync.align([0.0, 1.0, 2.0], [0.1, 0.9, 2.1])
    assert mapped == sorted(mapped)


def test_the_offset_is_zero_for_identical_envelopes():
    signal = np.zeros(300, dtype=np.float32)
    signal[[40, 150, 260]] = 1.0
    assert sync.measure_offset(signal, signal)["lag_seconds"] == 0.0


def test_the_offset_reports_a_shift():
    audio_env = np.zeros(300, dtype=np.float32)
    audio_env[[40, 150, 260]] = 1.0
    video_env = np.roll(audio_env, 8)
    measured = sync.measure_offset(audio_env, video_env)
    assert abs(measured["lag_seconds"]) == pytest.approx(0.08, abs=0.011)


def test_a_short_clip_with_a_music_bed_still_reports_zero():
    """A one-second render: the voice is 0.2-0.6 s, a quiet bed sits under the whole thing.

    Before the overlap penalty this measured -0.92 s, because a sliver of the tail correlated
    with itself better than the true alignment did.
    """
    voice = np.zeros(100, dtype=np.float32)
    voice[20:60] = 1.0
    bed = np.linspace(0.05, 0.15, 100, dtype=np.float32)
    mixed = np.clip(voice + bed, 0, None)
    measured = sync.measure_offset(voice, mixed)
    assert measured["lag_seconds"] == 0.0


def test_the_offset_never_reports_a_lag_without_enough_overlap():
    audio_env = np.zeros(100, dtype=np.float32)
    audio_env[98] = 1.0
    video_env = np.zeros(100, dtype=np.float32)
    video_env[0] = 1.0
    measured = sync.measure_offset(audio_env, video_env, max_lag_seconds=2.0)
    assert abs(measured["lag_seconds"]) <= 0.5


# ── what the frame actually looks like ──────────────────────────────────────
# These read the rendered pixels, because the layout bug they guard against (a line box centred
# instead of the ink) is invisible to every other kind of assertion.


def _fonts_ready() -> bool:
    return all("error" not in value for value in fonts.describe().values())


def _card_and_ink(image):
    """The card's box and the text's box, from the pixels, in frame coordinates."""
    pixels = np.asarray(image.convert("RGB")).astype(int)
    accent = np.array([0, 209, 178])
    teal = (np.abs(pixels - accent).max(axis=2) < 70)
    ys, xs = np.nonzero(teal)
    card = (ys > image.height * 0.25) & (ys < image.height * 0.85)
    if not card.any():
        return None, None
    box = (xs[card].min(), ys[card].min(), xs[card].max(), ys[card].max())
    bright = (pixels.min(axis=2) > 200)
    by, bx = np.nonzero(bright)
    inside = (by > box[1] + 5) & (by < box[3] - 5) & (bx > box[0] + 5) & (bx < box[2] - 5)
    if not inside.any():
        return box, None
    return box, (bx[inside].min(), by[inside].min(), bx[inside].max(), by[inside].max())


@pytest.mark.skipif(not _fonts_ready(), reason="no font for one of the scripts")
def test_one_line_sits_in_the_middle_of_its_card():
    spec = VideoSpec(
        scenes=[Scene(blocks=[TextBlock("نمو المبيعات", size=84, align="right")], seconds=1.0)],
        total_seconds=1.0,
    )
    box, ink = _card_and_ink(frames.render_frame(spec, 15))
    assert box and ink
    card_centre = (box[1] + box[3]) / 2
    ink_centre = (ink[1] + ink[3]) / 2
    assert abs(ink_centre - card_centre) <= 4, f"text is {(ink_centre - card_centre):+.0f}px off centre"


@pytest.mark.skipif(not _fonts_ready(), reason="no font for one of the scripts")
def test_two_lines_sit_in_the_middle_of_their_card():
    spec = VideoSpec(
        scenes=[Scene(blocks=[TextBlock("نمو المبيعات", size=84, align="right"),
                              TextBlock("الربع الأول", size=54, align="right")], seconds=1.0)],
        total_seconds=1.0,
    )
    box, ink = _card_and_ink(frames.render_frame(spec, 15))
    assert box and ink
    assert abs((ink[1] + ink[3]) / 2 - (box[1] + box[3]) / 2) <= 4


@pytest.mark.skipif(not _fonts_ready(), reason="no font for one of the scripts")
def test_a_space_between_two_runs_is_not_swallowed():
    """A run boundary must keep its space: ink widths hide it, advance widths keep it."""
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    whole = text.metrics(draw, "الربع الأول 2026", 54)
    left = text.metrics(draw, "الربع الأول", 54)
    right = text.metrics(draw, "2026", 54)
    assert whole.width - left.width - right.width >= 8


def test_an_arabic_line_that_starts_with_a_latin_name_still_reads_rtl():
    assert text._is_rtl("C2Z — الربع الأول 2026") is True
    assert text._is_rtl("C2Z video 2026") is False
    assert text._is_rtl("2026") is False


@pytest.mark.skipif(not _fonts_ready(), reason="no font for one of the scripts")
def test_a_space_at_a_run_boundary_stays_between_the_runs():
    """Both spaces survive, whichever way the line is laid out."""
    draw = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    whole = text.metrics(draw, "C2Z — الربع الأول 2026", 52)
    parts = sum(text.metrics(draw, part, 52).width
                for part in ("C2Z —", "الربع الأول", "2026"))
    assert whole.width - parts >= 16


@pytest.mark.skipif(not _fonts_ready(), reason="no font for one of the scripts")
def test_the_rendered_mixed_line_has_a_gap_on_both_sides_of_the_arabic_run():
    spec = VideoSpec(
        scenes=[Scene(blocks=[TextBlock("C2Z — الربع الأول 2026", size=52, align="right")],
                      seconds=1.0)],
        total_seconds=1.0,
    )
    pixels = np.asarray(frames.render_frame(spec, 15).convert("RGB")).astype(int)
    ink = (pixels.min(axis=2) > 200).any(axis=0)  # one boolean per column
    columns = np.nonzero(ink)[0]
    gaps: list[int] = []
    run = 0
    for column in range(columns.min(), columns.max() + 1):
        if ink[column]:
            if run:
                gaps.append(run)
            run = 0
        else:
            run += 1
    assert sum(1 for gap in gaps if gap >= 8) >= 2, f"gaps found: {gaps}"


def test_a_second_asset_name_does_not_swallow_the_next_keyword(tmp_path):
    """'بلوجو C2Z بصوت التعليق' names two assets; the logo is C2Z, not 'C2Z بصوت'."""
    store = assets.AssetStore(tmp_path / "store")
    parsed = brief.read(
        "اعمل فيديو عن نمو المبيعات بلوجو C2Z بصوت التعليق لمدة 26 ثانية", store)
    assert parsed.named_assets[:2] == ["C2Z", "التعليق"]
    assert [item["name"] for item in parsed.missing] == ["C2Z", "التعليق"]


def test_scene_boundaries_snap_to_measured_onsets():
    """The cut lands on a breath, not wherever an even split happens to fall."""
    onsets = [1.02, 2.06, 3.01, 4.02]
    spans = sync.segment_seconds(onsets, 4.1, 4)
    assert len(spans) == 4
    assert sum(spans) == pytest.approx(4.1, abs=0.01)
    boundaries = [sum(spans[:index]) for index in range(1, 4)]
    for boundary, onset in zip(boundaries, onsets[:3]):
        assert abs(boundary - onset) <= 0.12, (boundaries, onsets)


def test_every_card_keeps_a_beat_of_its_own():
    spans = sync.segment_seconds([0.01, 0.02], 4.0, 5)
    assert len(spans) == 5
    assert all(span >= 0.8 for span in spans)


@pytest.mark.skipif(not _fonts_ready(), reason="no font for one of the scripts")
def test_consecutive_cards_do_not_use_the_same_layout():
    """Same box, different words reads as a static video; the layouts must differ."""
    spec = VideoSpec(
        scenes=[Scene(blocks=[TextBlock("نمو المبيعات", size=84, align="right")], seconds=1.0),
                Scene(blocks=[TextBlock("عميل رجع تاني", size=84, align="right")], seconds=1.0)],
        total_seconds=2.0,
    )
    first = _card_and_ink(frames.render_frame(spec, 15))[0]
    second = _card_and_ink(frames.render_frame(spec, 45))[0]
    assert first and second
    assert (first[1], first[3]) != (second[1], second[3])
