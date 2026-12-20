"""Arabic text in a Latin frame: shaping, then one font per run.

Arabic must be shaped (letters joined) and reordered (right to left) before it is drawn, or
Pillow draws isolated letters in the wrong order. That is what ``arabic_reshaper`` and
``python-bidi`` are for; both are optional here because a host without them can still render
Latin, and a render that silently draws broken Arabic is worse than one that refuses.

The line is laid out as runs, each in its own font, right to left overall when the text is
Arabic. Every run is measured with its own font, so a mixed line keeps its spacing instead of
jumping where the script changes.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from PIL import ImageDraw, ImageFont

logger = logging.getLogger(__name__)

from tools.video_production import fonts


class ShapingUnavailable(RuntimeError):
    """Arabic text was requested and neither shaping engine is available."""


def raqm_available() -> bool:
    """Whether Pillow can shape Arabic itself (libraqm + harfbuzz).

    With raqm, Pillow takes the logical string and does the joining and the bidi reordering
    internally, which is better than doing it by hand: pre-shaping a string and then handing it
    to raqm applies both, and the result is mangled - the exact bug this module had first.
    """
    try:
        from PIL import features  # health: allow PLC0415 -- Pillow is optional; a session with no render never imports it

        return bool(features.check("raqm"))
    except Exception:  # no Pillow, or no raqm in it: shaping falls back, and says so by returning False
        logger.debug("video text: raqm is not available", exc_info=True)
        return False


def shapers_available() -> bool:
    try:
        # Presence is the whole point: both are optional, and Arabic needs both.
        import arabic_reshaper  # health: allow PLC0415 -- optional shaping extras, imported only when text is drawn
        import bidi  # health: allow PLC0415 -- same optional pair
    except ImportError:
        return False
    return True


def shape(text: str) -> str:
    """Join and reorder one Arabic string for drawing, for hosts without raqm.

    Latin-only text, and any text on a host with raqm, is returned as is: raqm wants the
    logical string.
    """
    if raqm_available() or not any(fonts.is_arabic(char) for char in str(text or "")):
        return str(text or "")
    try:
        # Optional extras: a host without them renders Latin and refuses Arabic, so they are
        # imported where the shaping happens, never at module load.
        import arabic_reshaper  # health: allow PLC0415 -- optional shaping extras, imported only when Arabic is drawn
        from bidi.algorithm import get_display  # health: allow PLC0415 -- the other half of the same optional pair
    except ImportError as exc:  # a missing shaper must be said, not worked around
        raise ShapingUnavailable(
            "Arabic text needs arabic_reshaper and python-bidi; install them or render Latin only"
        ) from exc
    return get_display(arabic_reshaper.reshape(str(text)))


@dataclass
class DrawnLine:
    width: int
    height: int


@dataclass
class LineMetrics:
    """Where a line's ink actually lands relative to the point it is drawn at.

    ``top``/``bottom`` are offsets from the drawing point, so a caller that wants the *ink*
    centred (rather than the font's line box) can place it exactly. They differ per font and
    per string: an Arabic line with no descenders has a different ink box from a Latin one,
    and using the line box instead is what puts text visibly low in a card.
    """

    width: int
    height: int
    top: int
    bottom: int


def _run_width(draw: ImageDraw.ImageDraw, chunk: str, script: str, size: int,
               overrides: Optional[dict[str, str]] = None) -> int:
    """How far the cursor moves after this run: its advance, not its ink.

    The difference is the spaces. A run that ends in a space has the same ink as one that does
    not, so measuring ink butts the next run straight against it - "الربع الأول2026" instead of
    "الربع الأول 2026" - which is a bug you only see in the rendered frame.
    """
    font = ImageFont.truetype(fonts.path_for(script, (overrides or {}).get(script)), size)
    if script == "arabic" and raqm_available():
        return round(draw.textlength(chunk, font=font, direction="rtl", language="ar"))
    return round(draw.textlength(chunk, font=font))


def _is_rtl(text: str) -> bool:
    """Whether the line reads right to left.

    The first strong character decides, the way HTML's ``dir=auto`` does - with one addition:
    a line that starts with a Latin brand name but is mostly Arabic reads as Arabic, because
    that is how an Arabic reader expects to enter it. Digits and punctuation are neutral here.
    """
    arabic = latin = 0
    first_strong: Optional[bool] = None
    for char in str(text or ""):
        if not char.isalpha():
            continue
        is_arabic = fonts.is_arabic(char)
        if first_strong is None:
            first_strong = is_arabic
        if is_arabic:
            arabic += 1
        else:
            latin += 1
    if first_strong is None:
        return False
    if arabic > latin:
        return True
    return first_strong


def _prepared_runs(text: str) -> list[tuple[str, str]]:
    """Script runs of the *original* text, each shaped on its own.

    Shaping per run, not per line, is the whole trick: ``get_display`` reorders a string, and
    splitting an already-reordered string by script scrambles it - which is exactly what the
    first version of this module drew.
    """
    prepared: list[tuple[str, str]] = []
    for script, chunk in fonts.runs(text):
        core = chunk.rstrip()
        prepared.append((script, shape(core) if script == "arabic" else core))
        # A boundary space gets its own run. Attached to the run before it, an RTL line puts
        # the gap on the wrong side of that run - "الربع الأولC2Z" - because the runs are placed
        # right to left while the space sits at the previous run's right edge. On its own the
        # space is just advance, so the gap lands between the two runs in either direction.
        if len(core) != len(chunk):
            prepared.append((script, chunk[len(core):]))
    return prepared


def _draw_run(draw: ImageDraw.ImageDraw, chunk: str, script: str, size: int,
              xy: tuple[int, int], fill, overrides: Optional[dict[str, str]] = None) -> None:
    """Draw one run. With raqm the Arabic run is drawn right to left in its own font."""
    font = ImageFont.truetype(fonts.path_for(script, (overrides or {}).get(script)), size)
    if script == "arabic" and raqm_available():
        draw.text(xy, chunk, font=font, fill=fill, direction="rtl", language="ar")
    else:
        draw.text(xy, chunk, font=font, fill=fill)


def metrics(draw: ImageDraw.ImageDraw, text: str, size: int,
            overrides: Optional[dict[str, str]] = None) -> LineMetrics:
    """The ink box of the drawn line: width, height, and the offsets from the drawing point."""
    width = 0
    top: Optional[int] = None
    bottom: Optional[int] = None
    for script, chunk in _prepared_runs(text):
        width += _run_width(draw, chunk, script, size, overrides)
        if not chunk.strip():
            continue  # a space has no ink; letting it into the ink box would drag the top to 0
        font = ImageFont.truetype(fonts.path_for(script, (overrides or {}).get(script)), size)
        _left, run_top, _right, run_bottom = draw.textbbox((0, 0), chunk, font=font)
        top = run_top if top is None else min(top, run_top)
        bottom = run_bottom if bottom is None else max(bottom, run_bottom)
    if top is None or bottom is None:
        return LineMetrics(width=0, height=0, top=0, bottom=0)
    return LineMetrics(width=width, height=max(0, bottom - top), top=top, bottom=bottom)


def measure(draw: ImageDraw.ImageDraw, text: str, size: int,
            overrides: Optional[dict[str, str]] = None) -> tuple[int, int]:
    """The size the drawn line will take, measured run by run in each run's own font."""
    found = metrics(draw, text, size, overrides)
    return found.width, found.height


def draw_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    *,
    xy: tuple[int, int],
    size: int,
    fill: tuple[int, int, int] = (255, 255, 255),
    anchor_right: bool = False,
    align_right_at: Optional[int] = None,
    ink_top: Optional[int] = None,
    overrides: Optional[dict[str, str]] = None,
) -> DrawnLine:
    """Draw one line at *xy*, right-aligned to *align_right_at* when asked.

    An Arabic line is laid out from the right: the first logical run sits at the right edge and
    the rest follow leftwards, each drawn in its own font. A Latin line runs left to right.
    """
    prepared = _prepared_runs(text)
    found = metrics(draw, text, size, overrides)
    width, height = found.width, found.height
    x, y = xy
    if ink_top is not None:
        # Place the ink, not the ascender line: the two differ by a font's internal leading,
        # which is enough to make centred text look low.
        y = ink_top - found.top
    if anchor_right and align_right_at is not None:
        x = align_right_at - width
    if _is_rtl(text):
        cursor = x + width
        for script, chunk in prepared:
            run_width = _run_width(draw, chunk, script, size, overrides)
            _draw_run(draw, chunk, script, size, (cursor - run_width, y), fill, overrides)
            cursor -= run_width
    else:
        cursor = x
        for script, chunk in prepared:
            _draw_run(draw, chunk, script, size, (cursor, y), fill, overrides)
            cursor += _run_width(draw, chunk, script, size, overrides)
    return DrawnLine(width=width, height=height)


def wrap(draw: ImageDraw.ImageDraw, text: str, *, size: int, max_width: int,
         overrides: Optional[dict[str, str]] = None) -> list[str]:
    """Greedy wrap on spaces, measured with the shaped line so a wrapped line stays honest."""
    words = str(text or "").split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if measure(draw, candidate, size, overrides)[0] <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines
