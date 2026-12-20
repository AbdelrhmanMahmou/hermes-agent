"""The drawing vocabulary: strokes, arrows, rules, bars, rings, frames, ticks, counters.

Everything here draws *part* of itself, driven by a 0..1 progress, so the element can be shown
being drawn rather than appearing whole. That is the whole difference between a video that
moves and a slide with a progress bar: a line that extends, an arrow that reaches its target, an
underline that sweeps, bars that grow, a ring that closes, a device outline that traces itself.

Shapes only. No text, no layout, no colour decisions beyond what the caller passes.
"""

from __future__ import annotations

import math
from typing import Sequence

from PIL import ImageDraw

from tools.video_production.motion import clamp01

Colour = tuple


def _points_along(start: tuple[float, float], end: tuple[float, float], progress: float):
    """The partial segment: from *start* to wherever the pen has reached."""
    x0, y0 = start
    x1, y1 = end
    return (x0, y0, x0 + (x1 - x0) * progress, y0 + (y1 - y0) * progress)


def stroke(draw: ImageDraw.ImageDraw, points: Sequence[tuple[float, float]], progress: float,
           colour: Colour, width: int = 8) -> None:
    """A polyline that extends along its own path as *progress* rises."""
    points = [(float(x), float(y)) for x, y in points]
    if len(points) < 2 or progress <= 0:
        return
    lengths = [math.dist(points[index], points[index + 1]) for index in range(len(points) - 1)]
    total = sum(lengths) or 1.0
    remaining = total * clamp01(progress)
    drawn = [points[0]]
    for index, length in enumerate(lengths):
        if remaining >= length:
            drawn.append(points[index + 1])
            remaining -= length
        else:
            share = remaining / length if length else 0.0
            ax, ay = points[index]
            bx, by = points[index + 1]
            drawn.append((ax + (bx - ax) * share, ay + (by - ay) * share))
            break
    if len(drawn) >= 2:
        draw.line(drawn, fill=colour, width=width, joint="curve")
        radius = max(1, width // 2)
        for x, y in (drawn[0], drawn[-1]):
            draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=colour)


def arrow(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float],
          progress: float, colour: Colour, width: int = 8, head: float = 30.0) -> None:
    """A shaft that grows to its target; the head lands last, when the shaft arrives."""
    if progress <= 0:
        return
    stroke(draw, [start, end], progress, colour, width)
    if progress < 0.82:
        return
    x0, y0 = start
    x1, y1 = end
    angle = math.atan2(y1 - y0, x1 - x0)
    size = head * clamp01((progress - 0.82) / 0.18)
    for offset in (2.5, -2.5):
        draw.line(
            [(x1, y1), (x1 - size * math.cos(angle + offset), y1 - size * math.sin(angle + offset))],
            fill=colour, width=width, joint="curve")


def rule(draw: ImageDraw.ImageDraw, y: float, left: float, right: float, progress: float,
         colour: Colour, width: int = 10, from_right: bool = True) -> None:
    """An underline that sweeps on from one end."""
    if progress <= 0:
        return
    span = (right - left) * clamp01(progress)
    if from_right:
        box = (right - span, y - width / 2, right, y + width / 2)
    else:
        box = (left, y - width / 2, left + span, y + width / 2)
    draw.rounded_rectangle(box, radius=width // 2, fill=colour)


def bars(draw: ImageDraw.ImageDraw, box: tuple[float, float, float, float],
         values: Sequence[float], progress: float, colour: Colour, *, gap: float = 0.35,
         stagger: float = 0.22) -> None:
    """A bar chart that grows from the baseline, one bar after another."""
    left, top, right, bottom = box
    count = len(values)
    if not count or progress <= 0:
        return
    peak = max(values) or 1.0
    slot = (right - left) / count
    bar_width = slot * (1.0 - gap)
    for index, value in enumerate(values):
        start = index * stagger
        grown = clamp01((progress - start) / max(0.2, 1.0 - start))
        if grown <= 0:
            continue
        height = (bottom - top) * (value / peak) * grown
        x0 = left + slot * index + (slot - bar_width) / 2
        draw.rounded_rectangle((x0, bottom - height, x0 + bar_width, bottom),
                               radius=int(min(bar_width / 2, 12)), fill=colour)


def ring(draw: ImageDraw.ImageDraw, centre: tuple[float, float], radius: float, progress: float,
         colour: Colour, width: int = 10, start_angle: float = -90.0) -> None:
    """A circle that closes as *progress* rises."""
    if progress <= 0:
        return
    sweep = 360.0 * clamp01(progress)
    x, y = centre
    draw.arc((x - radius, y - radius, x + radius, y + radius), start_angle,
             start_angle + sweep, fill=colour, width=width)


def frame(draw: ImageDraw.ImageDraw, box: tuple[float, float, float, float], progress: float,
          colour: Colour, width: int = 8, radius: int = 28) -> None:
    """A rounded outline that traces itself: top, right, bottom, left."""
    if progress <= 0:
        return
    left, top, right, bottom = box
    corners = [(left + radius, top), (right - radius, top), (right, top + radius),
               (right, bottom - radius), (right - radius, bottom), (left + radius, bottom),
               (left, bottom - radius), (left, top + radius), (left + radius, top)]
    stroke(draw, corners, progress, colour, width)


def tick(draw: ImageDraw.ImageDraw, centre: tuple[float, float], size: float, progress: float,
         colour: Colour, width: int = 12) -> None:
    """A check mark, drawn in two strokes."""
    x, y = centre
    first = (x - size * 0.45, y)
    middle = (x - size * 0.1, y + size * 0.35)
    last = (x + size * 0.5, y - size * 0.4)
    stroke(draw, [first, middle], clamp01(progress / 0.45), colour, width)
    stroke(draw, [middle, last], clamp01((progress - 0.4) / 0.6), colour, width)


def counter(value: float, progress: float, *, start: float = 0.0) -> str:
    """A number counting up to *value*: the digit is the caller's, never derived from anything."""
    reached = start + (value - start) * clamp01(progress)
    return f"{round(reached):,}"
