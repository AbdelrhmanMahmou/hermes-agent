"""Sound made from arithmetic: a music bed, a whoosh, a tone.

No sample library is involved. Each effect is a numpy array built from an envelope and a
carrier, which keeps the package dependency-light and makes the audio as reproducible as the
frames. Everything is mono at the pipeline's sample rate; the mix is written as a plain WAV
that ffmpeg reads without a codec hunt.
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from typing import Iterable

import numpy as np

SAMPLE_RATE = 44_100


def silence(seconds: float, rate: int = SAMPLE_RATE) -> np.ndarray:
    return np.zeros(max(0, round(seconds * rate)), dtype=np.float32)


def envelope(length: int, attack: float, release: float, rate: int = SAMPLE_RATE) -> np.ndarray:
    """A trapezoid: a fade in, a flat body, a fade out. Never a click at either end."""
    out = np.ones(length, dtype=np.float32)
    a = min(length, max(0, int(attack * rate)))
    r = min(length - a, max(0, int(release * rate)))
    if a:
        out[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    if r:
        out[length - r:] = np.linspace(1.0, 0.0, r, dtype=np.float32)
    return out


def tone(freq: float, seconds: float, *, rate: int = SAMPLE_RATE, amp: float = 0.2,
         attack: float = 0.01, release: float = 0.05) -> np.ndarray:
    length = max(1, round(seconds * rate))
    t = np.arange(length, dtype=np.float32) / rate
    carrier = np.sin(2 * math.pi * freq * t).astype(np.float32)
    return carrier * envelope(length, attack, release, rate) * float(amp)


def whoosh(seconds: float = 0.35, *, rate: int = SAMPLE_RATE, amp: float = 0.18,
           seed: int = 7) -> np.ndarray:
    """Filtered noise sweeping down: a transition sound, built from noise and a moving average."""
    length = max(1, round(seconds * rate))
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(length).astype(np.float32)
    # A short moving average is a cheap low-pass whose width sweeps: wide at the start, narrow at
    # the end, which is the shape of a whoosh.
    out = np.empty_like(noise)
    window = 1
    step = max(1, length // 32)
    for start in range(0, length, step):
        end = min(length, start + step)
        window = max(1, int(48 * (1.0 - start / length)) + 1)
        kernel = np.ones(window, dtype=np.float32) / window
        out[start:end] = np.convolve(noise[start:end], kernel, mode="same")
    return out * envelope(length, 0.02, seconds * 0.6, rate) * float(amp)


def bed(seconds: float, *, rate: int = SAMPLE_RATE, amp: float = 0.06,
        root: float = 110.0) -> np.ndarray:
    """A quiet drone: two detuned sines and a slow tremolo, so it sits under a voice."""
    length = max(1, round(seconds * rate))
    t = np.arange(length, dtype=np.float32) / rate
    tone_a = np.sin(2 * math.pi * root * t)
    tone_b = 0.6 * np.sin(2 * math.pi * (root * 1.5) * t)
    tremolo = 0.85 + 0.15 * np.sin(2 * math.pi * 0.2 * t)
    return ((tone_a + tone_b) * tremolo).astype(np.float32) * envelope(length, 0.5, 0.8, rate) * float(amp)


def mix(tracks: Iterable[np.ndarray], length: int) -> np.ndarray:
    """Sum tracks into one buffer of *length*, each padded at the front as given."""
    out = np.zeros(length, dtype=np.float32)
    for track in tracks:
        piece = track[:length]
        out[: len(piece)] += piece
    return out


def place(track: np.ndarray, at_seconds: float, length: int, rate: int = SAMPLE_RATE) -> np.ndarray:
    """A buffer with *track* starting at *at_seconds*."""
    out = np.zeros(length, dtype=np.float32)
    start = max(0, round(at_seconds * rate))
    end = min(length, start + len(track))
    if end > start:
        out[start:end] = track[: end - start]
    return out


def write_wav(path: Path, samples: np.ndarray, *, rate: int = SAMPLE_RATE) -> Path:
    """16-bit mono PCM. Clipped, not scaled: a mix that would clip is a mix to fix."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    clipped = np.clip(samples, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(int(rate))
        handle.writeframes(pcm.tobytes())
    return path


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(Path(path)), "rb") as handle:
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
        channels = handle.getnchannels()
    data = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def resample(samples: np.ndarray, rate_from: int, rate_to: int) -> np.ndarray:
    """Linear resampling: good enough for a voiceover that is about to be encoded to AAC."""
    if rate_from == rate_to or len(samples) == 0:
        return samples.astype(np.float32)
    duration = len(samples) / float(rate_from)
    target = max(1, round(duration * rate_to))
    src = np.linspace(0.0, duration, len(samples), endpoint=False)
    dst = np.linspace(0.0, duration, target, endpoint=False)
    return np.interp(dst, src, samples).astype(np.float32)


def pad_or_trim(samples: np.ndarray, seconds: float, rate: int = SAMPLE_RATE) -> np.ndarray:
    target = max(1, round(seconds * rate))
    if len(samples) >= target:
        return samples[:target]
    return np.concatenate([samples, np.zeros(target - len(samples), dtype=np.float32)])


def energy_envelope(samples: np.ndarray, rate: int, *, hop: float = 0.01) -> np.ndarray:
    """Short-time RMS, one value per *hop* seconds: what an onset detector looks at."""
    step = max(1, round(hop * rate))
    count = max(1, len(samples) // step)
    trimmed = samples[: count * step].reshape(count, step)
    return np.sqrt(np.mean(trimmed.astype(np.float64) ** 2, axis=1)).astype(np.float32)


def onsets(samples: np.ndarray, rate: int, *, hop: float = 0.01, floor: float = 0.02,
           min_gap: float = 0.25) -> list[float]:
    """Where speech starts again: a rise in energy after a quiet stretch.

    This is what binds a scene to a sentence: the first onset after a pause is a boundary a
    viewer can hear, which is more reliable than counting words.
    """
    env = energy_envelope(samples, rate, hop=hop)
    if env.size == 0:
        return []
    peak = float(env.max())
    if peak <= 0:
        return []
    threshold = max(floor, peak * 0.12)
    found: list[float] = []
    quiet = True
    for index, value in enumerate(env):
        if quiet and value >= threshold:
            moment = index * hop
            if not found or moment - found[-1] >= min_gap:
                found.append(round(moment, 3))
            quiet = False
        elif not quiet and value < threshold * 0.6:
            quiet = True
    return found


def _wav_header_is_sane(path: Path) -> bool:
    try:
        with wave.open(str(path), "rb") as handle:
            return handle.getnframes() > 0
    except (wave.Error, OSError, struct.error):
        return False
