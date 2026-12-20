"""The drawing vocabulary: each shape must be *partly* drawn at a partial progress."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tools.video_production import draw, motion

ACCENT = (0, 209, 178, 255)


def _canvas(width: int = 400, height: int = 400):
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    return image, ImageDraw.Draw(image)


def _ink(image) -> int:
    return int((np.asarray(image)[:, :, 3] > 0).sum())


def test_a_stroke_extends_along_its_path():
    image, pen = _canvas()
    draw.stroke(pen, [(20, 200), (380, 200)], 0.25, ACCENT, width=6)
    quarter = _ink(image)
    image, pen = _canvas()
    draw.stroke(pen, [(20, 200), (380, 200)], 1.0, ACCENT, width=6)
    full = _ink(image)
    assert 0 < quarter < full
    assert quarter == pytest.approx(full * 0.25, rel=0.25)


def test_a_stroke_at_zero_progress_draws_nothing():
    image, pen = _canvas()
    draw.stroke(pen, [(20, 20), (380, 380)], 0.0, ACCENT)
    assert _ink(image) == 0


def test_an_arrow_lands_its_head_only_when_the_shaft_arrives():
    shaft, pen = _canvas()
    draw.arrow(pen, (40, 300), (360, 100), 0.5, ACCENT)
    head, pen = _canvas()
    draw.arrow(pen, (40, 300), (360, 100), 1.0, ACCENT)
    assert _ink(shaft) < _ink(head)


def test_a_rule_sweeps_from_the_end_it_is_told_to():
    image, pen = _canvas()
    draw.rule(pen, 200, 50, 350, 0.4, ACCENT, width=10, from_right=True)
    ink = np.asarray(image)[:, :, 3] > 0
    columns = np.nonzero(ink.any(axis=0))[0]
    assert columns.max() == pytest.approx(350, abs=3)
    assert columns.min() > 200


def test_bars_grow_from_the_baseline_one_after_another():
    image, pen = _canvas()
    draw.bars(pen, (40, 60, 360, 340), [1.0, 2.0, 3.0, 4.0], 0.5, ACCENT, stagger=0.25)
    ink = np.asarray(image)[:, :, 3] > 0
    heights = [int(ink[:, column].sum()) for column in (80, 160, 240, 320)]
    assert heights[0] > heights[-1]  # the first bar is furthest along
    assert heights[-1] >= 0


def test_a_ring_closes_as_progress_rises():
    image, pen = _canvas()
    draw.ring(pen, (200, 200), 120, 0.3, ACCENT, width=8)
    partial = _ink(image)
    image, pen = _canvas()
    draw.ring(pen, (200, 200), 120, 1.0, ACCENT, width=8)
    assert partial < _ink(image)


def test_a_frame_traces_its_whole_outline():
    image, pen = _canvas()
    draw.frame(pen, (40, 40, 360, 360), 0.4, ACCENT, width=6, radius=20)
    ink = np.asarray(image)[:, :, 3] > 0
    assert ink[40, :].any()          # the top edge is drawn first
    assert not ink[360, 200]         # the bottom edge has not been reached yet
    image, pen = _canvas()
    draw.frame(pen, (40, 40, 360, 360), 1.0, ACCENT, width=6, radius=20)
    assert (np.asarray(image)[:, :, 3] > 0)[360, 200]


def test_a_tick_draws_in_two_strokes():
    image, pen = _canvas()
    draw.tick(pen, (200, 200), 160, 0.3, ACCENT)
    first = _ink(image)
    image, pen = _canvas()
    draw.tick(pen, (200, 200), 160, 1.0, ACCENT)
    assert 0 < first < _ink(image)


def test_a_counter_counts_up_to_the_number_it_is_given():
    assert draw.counter(2026, 0.0) == "0"
    assert draw.counter(2026, 1.0) == "2,026"
    midway = int(draw.counter(2026, 0.5).replace(",", ""))
    assert 0 < midway < 2026


def test_easing_is_monotonic_and_reaches_both_ends():
    values = [motion.ease_out(index / 20) for index in range(21)]
    assert values[0] == 0.0 and values[-1] == 1.0
    assert values == sorted(values)
    assert motion.local(0.5, 0.25, 0.5) == pytest.approx(0.5)
    assert motion.local(0.1, 0.25, 0.5) == 0.0
    assert motion.local(0.9, 0.25, 0.5) == 1.0
