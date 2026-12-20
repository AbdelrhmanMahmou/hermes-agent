"""ffmpeg: the PNG sequence, the mix, the measurements, and the sheet a human looks at.

Assembly is one ffmpeg call, because two would decode the frames twice. The settings are the
ones that were proven to work: libx264 at crf 18, yuv420p for compatibility, AAC at 192k, and
an explicit duration so a stray frame cannot make the file longer than intended.

The measurements are separate calls: ffprobe for the container and stream facts, ffmpeg's
ebur128 filter for loudness. Ducking is its own call because it is a filter graph over two
inputs, and a graph that is easy to read is a graph that is easy to fix.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, Optional, Sequence

from PIL import Image

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


class FFmpegError(RuntimeError):
    """ffmpeg refused or failed; the message carries its own last lines."""


def _run(args: Sequence[str], *, timeout: float = 1800) -> subprocess.CompletedProcess:
    result = subprocess.run(list(args), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode != 0:
        tail = "\n".join((result.stderr or "").strip().splitlines()[-6:])
        raise FFmpegError(f"{args[0]} exited {result.returncode}: {tail}")
    return result


def available() -> dict[str, bool]:
    """Whether the two binaries this package cannot work without are on the path."""
    out = {}
    for name in (FFMPEG, FFPROBE):
        try:
            _run([name, "-version"], timeout=20)
            out[name] = True
        except (FFmpegError, OSError, subprocess.SubprocessError):
            out[name] = False
    return out


def encode(
    frames_dir: Path,
    audio_path: Optional[Path],
    out_path: Path,
    *,
    fps: int,
    duration: Optional[float] = None,
    crf: int = 18,
    audio_bitrate: str = "192k",
) -> Path:
    """The PNG sequence plus the mix becomes the video."""
    frames_dir, out_path = Path(frames_dir), Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-framerate", str(fps), "-i", str(frames_dir / "frame_%05d.png"),
    ]
    if audio_path is not None and Path(audio_path).exists():
        args += ["-i", str(Path(audio_path))]
    args += ["-c:v", "libx264", "-crf", str(crf), "-pix_fmt", "yuv420p"]
    if audio_path is not None and Path(audio_path).exists():
        args += ["-c:a", "aac", "-b:a", audio_bitrate]
    if duration:
        args += ["-t", f"{duration:.3f}"]
    args += [str(out_path)]
    _run(args)
    return out_path


def probe(path: Path) -> dict[str, Any]:
    """Duration, streams and frame count, as ffprobe reports them."""
    result = _run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
                   "-show_streams", str(Path(path))])
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    return {
        "duration": float(data.get("format", {}).get("duration") or 0.0),
        "video_codec": video.get("codec_name", ""),
        "pix_fmt": video.get("pix_fmt", ""),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": video.get("r_frame_rate", ""),
        "frames": int(video.get("nb_frames") or 0),
        "audio_codec": audio.get("codec_name", ""),
        "audio_sample_rate": int(audio.get("sample_rate") or 0),
    }


def audio_level(path: Path) -> dict[str, float]:
    """Mean and max volume of the finished file, in dB, from ffmpeg's volumedetect.

    A stream that exists is not audio that plays: an empty AAC track is 2 kb/s and passes every
    duration and codec check. This is the measurement that tells the difference.
    """
    result = _run([FFMPEG, "-hide_banner", "-nostats", "-i", str(Path(path)),
                   "-af", "volumedetect", "-f", "null", "-"])
    levels: dict[str, float] = {}
    for line in (result.stderr or "").splitlines():
        for key in ("mean_volume", "max_volume"):
            if key in line:
                try:
                    levels[key] = float(line.split(key + ":")[1].split("dB")[0].strip())
                except (IndexError, ValueError):
                    continue
    return levels


def loudness(path: Path) -> dict[str, float]:
    """Integrated loudness and true peak, from ffmpeg's own ebur128 filter."""
    result = _run([FFMPEG, "-hide_banner", "-nostats", "-i", str(Path(path)),
                   "-filter_complex", "ebur128=peak=true", "-f", "null", "-"])
    text = result.stderr or ""
    summary = text.rsplit("Summary:", 1)[-1]
    values = {"integrated_lufs": 0.0, "true_peak_db": 0.0}
    for line in summary.splitlines():
        line = line.strip()
        if line.startswith("I:"):
            values["integrated_lufs"] = float(line.split()[1])
        elif line.startswith("Peak:"):
            values["true_peak_db"] = float(line.split()[1])
    return values


def duck(music: Path, voice: Path, out_path: Path, *, threshold: float = 0.02,
         ratio: float = 8.0) -> Path:
    """Music under the voice, by sidechain compression keyed on the voice.

    This is real ducking rather than a fixed volume drop: the music is loud in the pauses and
    steps back whenever the voice is present.
    """
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    graph = (
        f"[1:a]asplit=2[voice][key];"
        f"[0:a][key]sidechaincompress=threshold={threshold}:ratio={ratio}:attack=5:release=250[ducked];"
        f"[ducked][voice]amix=inputs=2:duration=longest:dropout_transition=0[out]"
    )
    _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(Path(music)),
          "-i", str(Path(voice)), "-filter_complex", graph, "-map", "[out]",
          "-ac", "1", "-ar", "44100", str(out_path)])
    return out_path


def loudnorm(src: Path, out_path: Path, *, target_lufs: float = -14.0) -> Path:
    """Bring the finished mix to a delivery loudness, single pass."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    _run([FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(Path(src)),
          "-af", f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11", "-ac", "1", "-ar", "44100",
          str(out_path)])
    return out_path


def contact_sheet(frames: Sequence[Path], out_path: Path, *, columns: int = 6, rows: int = 4,
                  thumb_width: int = 240) -> Path:
    """A grid of evenly spaced frames: the one picture a person can review before shipping."""
    picks = list(frames)
    wanted = columns * rows
    if not picks:
        raise ValueError("no frames to put on a sheet")
    if len(picks) > wanted:
        # Even sampling hides motion: two neighbours a second apart look identical. Sampling
        # the first second of every scene densely is what makes an animation visible on paper.
        step = max(1, len(picks) // wanted)
        picks = picks[::step][:wanted]
    thumbs = []
    for path in picks:
        image = Image.open(path).convert("RGB")
        ratio = thumb_width / float(image.width or 1)
        thumbs.append(image.resize((thumb_width, max(1, int(image.height * ratio))), Image.LANCZOS))
    thumb_height = max(image.height for image in thumbs)
    sheet = Image.new("RGB", (columns * thumb_width, rows * thumb_height), (8, 9, 12))
    for index, image in enumerate(thumbs):
        sheet.paste(image, ((index % columns) * thumb_width, (index // columns) * thumb_height))
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    return out_path
