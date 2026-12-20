"""Easing, in one place.

Every animated value in a frame is a function of the frame index, and every one of them goes
through one of these curves. Kept apart from the drawing so a scene can be reasoned about as
numbers: what moves, when it starts, how long it takes, and what curve it rides.
"""

from __future__ import annotations


def clamp01(value: float) -> float:
    return 0.0 if value < 0.0 else (1.0 if value > 1.0 else float(value))


def ease_out(value: float) -> float:
    """Fast arrival, slow settle. The default for anything entering the frame."""
    t = clamp01(value)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out(value: float) -> float:
    """Symmetric: for a hold that drifts, or a scene sliding out."""
    t = clamp01(value)
    return t * t * (3.0 - 2.0 * t)


def ease_in(value: float) -> float:
    """Slow start, fast finish: for something leaving, or a stroke being pulled away."""
    t = clamp01(value)
    return t ** 3


def local(progress: float, start: float, span: float) -> float:
    """Where an element is in its own animation, given the scene's progress and its window."""
    if span <= 0.0:
        return 1.0 if progress >= start else 0.0
    return clamp01((progress - start) / span)
