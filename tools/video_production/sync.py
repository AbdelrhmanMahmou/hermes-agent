"""Binding scenes to what the voiceover actually does.

Two separate jobs, and both have to come out exact or the video feels dubbed:

* **alignment** - given the scene boundaries the script intends and the onsets the voiceover
  actually has, find the monotonic mapping with the least total distance. That is a dynamic
  program over two short sequences, and it is why a scene never starts mid-sentence.
* **the offset check** - after the render, measure whether the audio sits where the picture
  does. The check compares the voice's energy envelope against the frames' change signal; a
  correct render gives a lag of zero, and a lag that is not zero is a bug, not a style.
"""

from __future__ import annotations

from itertools import pairwise
from typing import Sequence

import numpy as np


def align(boundaries: Sequence[float], onsets: Sequence[float], *, tolerance: float = 0.45) -> list[float]:
    """Map each intended boundary to an onset, monotonically, minimising total distance.

    Falls back to the intended boundary when there is no onset close enough: a scene start is
    better placed where the script says than pinned to a breath two seconds away.
    """
    intended = [float(value) for value in boundaries]
    candidates = sorted(float(value) for value in onsets)
    if not intended or not candidates:
        return intended
    n, m = len(intended), len(candidates)
    inf = float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    take: list[list[bool]] = [[False] * (m + 1) for _ in range(n + 1)]
    for j in range(m + 1):
        cost[0][j] = 0.0
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            skip = cost[i][j - 1]
            use = cost[i - 1][j - 1] + abs(intended[i - 1] - candidates[j - 1])
            if use <= skip:
                cost[i][j] = use
                take[i][j] = True
            else:
                cost[i][j] = skip
    chosen: list[float] = []
    i, j = n, m
    while i > 0 and j > 0:
        if take[i][j]:
            chosen.append(candidates[j - 1])
            i -= 1
            j -= 1
        else:
            j -= 1
    chosen.reverse()
    out: list[float] = []
    for index, value in enumerate(intended):
        match = chosen[index] if index < len(chosen) else None
        out.append(float(match) if match is not None and abs(match - value) <= tolerance else value)
    return out


def frame_change_signal(frames: Sequence[np.ndarray]) -> np.ndarray:
    """How much each frame differs from the one before: where the picture does something."""
    if len(frames) < 2:
        return np.zeros(len(frames), dtype=np.float32)
    diffs = [0.0]
    for previous, current in pairwise(frames):
        diffs.append(float(np.mean(np.abs(current.astype(np.float32) - previous.astype(np.float32)))))
    return np.asarray(diffs, dtype=np.float32)


def measure_offset(audio_env: np.ndarray, video_env: np.ndarray, *, hop: float = 0.01,
                   max_lag_seconds: float = 1.0,
                   min_overlap: float = 0.5) -> dict[str, float]:
    """The lag between the two envelopes, in seconds, by normalised cross-correlation.

    Positive means the audio arrives *after* the picture. Zero is the only acceptable answer
    for a finished render; the pipeline fails the check rather than reporting a near miss.

    A lag is only scored when it leaves at least ``min_overlap`` of the shorter envelope in
    view, and every score is scaled by the fraction that overlapped. Both matter: the plain
    normalised dot product divides by the norms of the *overlapping* slices, so a handful of
    loud samples at a far lag can out-score the true alignment and the check then reports a
    lag no listening test would agree with. Scaling by the overlap makes lags comparable.
    """
    a = np.asarray(audio_env, dtype=np.float64)
    v = np.asarray(video_env, dtype=np.float64)
    if a.size == 0 or v.size == 0:
        return {"lag_seconds": 0.0, "score": 0.0, "measurable": False}
    # A flat envelope has no landmarks: every lag correlates equally, and the highest score is
    # noise. Saying so is honest; reporting a number from it is a false alarm dressed as rigour.
    spread = float(np.std(a)) / (float(np.mean(np.abs(a))) or 1.0)
    if spread < 0.05:
        return {"lag_seconds": 0.0, "score": 0.0, "measurable": False}
    a = a - a.mean()
    v = v - v.mean()
    shorter = min(a.size, v.size)
    reach = int(shorter * max(0.0, 1.0 - float(min_overlap)))
    limit = max(0, min(round(max_lag_seconds / hop), reach))
    best_lag, best_score = 0, -2.0
    for lag in range(-limit, limit + 1):
        if lag >= 0:
            left, right = v[: v.size - lag], a[lag:]
        else:
            left, right = v[-lag:], a[: a.size + lag]
        if left.size < 8:
            continue
        denominator = float(np.linalg.norm(left) * np.linalg.norm(right))
        if denominator <= 0:
            continue
        score = float(np.dot(left, right) / denominator) * (left.size / float(shorter))
        if score > best_score:
            best_lag, best_score = lag, score
    return {"lag_seconds": round(best_lag * hop, 3), "score": round(best_score, 4),
            "measurable": best_score > 0.25}


def segment_seconds(onsets: Sequence[float], total: float, count: int, *,
                    min_seconds: float = 0.8) -> list[float]:
    """Split a voiceover into *count* segments, every boundary snapped to a measured onset.

    An even split ignores the narration: it cuts a sentence in the middle when the speaker
    paused late. The boundaries here start from even splits and move to the nearest onset
    inside a window, which keeps the cut on a breath instead of inside a word.
    """
    total = float(total)
    count = int(count)
    if count <= 0 or total <= 0:
        return []
    if count == 1:
        return [round(total, 3)]
    candidates = sorted(float(value) for value in onsets if 0.0 < float(value) < total)
    window = total / (2.0 * count)
    bounds = [0.0]
    for index in range(1, count):
        target = total * index / count
        near = [value for value in candidates if abs(value - target) <= window]
        snapped = min(near, key=lambda value: abs(value - target)) if near else target
        if snapped - bounds[-1] < min_seconds:
            snapped = bounds[-1] + min_seconds
        bounds.append(snapped)
    if total - bounds[-1] < min_seconds:  # the last card keeps a beat of its own
        bounds[-1] = max(bounds[-2] + min_seconds, total - min_seconds)
    bounds.append(total)
    return [round(bounds[index + 1] - bounds[index], 3) for index in range(count)]
