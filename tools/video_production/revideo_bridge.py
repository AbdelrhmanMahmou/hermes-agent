"""Rendering through Revideo: a JSON spec in, an mp4 out.

The Python side keeps what it is good at - reading a plain-language request, resolving the
user's assets, refusing when one is missing - and hands the drawing to Revideo, whose text
stack is Chromium's: Arabic is shaped and laid out right without a library of ours in the path.

Nothing here invents a fallback: if Node or the project's dependencies are not installed, the
caller is told, and the Pillow renderer stays the explicit choice rather than a silent one.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

def project_root() -> Path:
    """The render project: an override for a test or a second project, else the bundled one."""
    override = os.environ.get("HERMES_REVIDEO_PROJECT")  # health: allow HX002 -- a project-path override, not a behavioural setting
    return Path(override) if override else Path(__file__).parent / "revideo"


def available() -> bool:
    """Node plus an installed project. Without both, a render would fail after the wait."""
    return bool(shutil.which("node")) and (project_root() / "node_modules").is_dir()


def render(spec: dict[str, Any], out_name: str = "spec-video.mp4",
           timeout: float = 1800.0) -> Path:
    """Write the spec, run the renderer, return the file it wrote.

    The output path is relative to the project's ``output/`` directory because that is what
    the renderer resolves; an absolute path there writes ``output/<the whole path>`` and then
    cannot find its own file.
    """
    if not available():
        raise RuntimeError(
            "Revideo is not installed: run `npm install` in tools/video_production/revideo "
            "(needs node) before rendering through it")
    spec_path = project_root() / "src" / "spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    result = subprocess.run(
        ["node", "render.mjs", out_name], stdin=subprocess.DEVNULL, cwd=str(project_root()), capture_output=True, text=True,
        timeout=timeout, check=False)
    output = project_root() / "output" / out_name
    if result.returncode != 0 or not output.is_file():
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-6:]
        raise RuntimeError("Revideo render failed: " + " | ".join(tail))
    return output


def audio_level(path: Path) -> dict[str, float]:
    """The real level of the finished file, in dB. A stream existing proves nothing.

    Measured with ffmpeg's volumedetect on the muxed mp4, not on the source wav: the whole
    point is to catch a mix that went in empty.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not on PATH: cannot measure the audio level")
    done = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300, check=False)
    levels: dict[str, float] = {}
    for line in (done.stderr or "").splitlines():
        for key in ("mean_volume", "max_volume"):
            if key in line:
                try:
                    levels[key] = float(line.split(key + ":")[1].split("dB")[0].strip())
                except (IndexError, ValueError):
                    continue
    return levels


def mux_audio(video: Path, audio: Path, out_path: Path) -> Path:
    """Put the narration into the rendered picture, then prove it is audible.

    Revideo's own <Audio> element did not receive the file in this setup, and a stream that
    exists but is empty is the worst outcome: it passes every duration check. So the audio is
    muxed here with ffmpeg, and the result is measured - below -50 dB mean the render fails
    instead of shipping.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not on PATH: cannot mux the narration")
    done = subprocess.run(
        # -map is the whole fix: without it ffmpeg takes the first audio stream, which is the
        # renderer's own silent track, and the narration is dropped on the floor.
        ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(audio),
         "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_path)],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1800, check=False)
    if done.returncode != 0 or not out_path.is_file():
        tail = (done.stderr or "").strip().splitlines()[-4:]
        raise RuntimeError("muxing the narration failed: " + " | ".join(tail))
    levels = audio_level(out_path)
    if levels.get("mean_volume", -91.0) < -50.0:
        raise RuntimeError(
            f"الصوت في الفايل صامت (mean_volume {levels.get('mean_volume')} dB) — الرندر مرفوض")
    return out_path


def mix_audio(video: Path, voice: Path, out_path: Path, *, bed: Optional[Path] = None,
              target_lufs: float = -14.0) -> Path:
    """Picture + narration + a music bed ducked under it, then measured.

    The bed is synthesised elsewhere (no licence question, nothing pulled off the internet).
    Ducking is ffmpeg's sidechain compressor keyed on the voice, so the music steps back while
    he speaks and comes back in the gaps. The finished file is measured twice: loudness for the
    mix, volumedetect for the proof that there is sound at all.
    """
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not on PATH: cannot mix the audio")
    command = ["ffmpeg", "-y", "-v", "error", "-i", str(video), "-i", str(voice)]
    if bed is not None:
        command += ["-i", str(bed)]
        graph = (
            "[2:a]volume=0.9[bed];"
            "[bed][1:a]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=400[ducked];"
            "[1:a][ducked]amix=inputs=2:duration=first:dropout_transition=0[mixed];"
            f"[mixed]loudnorm=I={target_lufs}:TP=-1.5:LRA=11[aout]"
        )
    else:
        graph = f"[1:a]loudnorm=I={target_lufs}:TP=-1.5:LRA=11[aout]"
    command += ["-map", "0:v:0", "-filter_complex", graph, "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_path)]
    done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1800, check=False)
    if done.returncode != 0 or not out_path.is_file():
        tail = (done.stderr or "").strip().splitlines()[-5:]
        raise RuntimeError("mixing the audio failed: " + " | ".join(tail))
    levels = audio_level(out_path)
    if levels.get("mean_volume", -91.0) < -50.0:
        raise RuntimeError(
            f"الصوت في الفايل صامت (mean_volume {levels.get('mean_volume')} dB) — الرندر مرفوض")
    return out_path


def spec_from_video_spec(spec, *, audio: Optional[str] = None) -> dict[str, Any]:
    """Our own spec, translated into the renderer's. Text and elements only; no invention."""
    return {
        "size": {"x": spec.width, "y": spec.height},
        "fps": spec.fps,
        "audio": audio,
        "scenes": [
            {
                "text": " ".join(block.text for block in scene.blocks),
                "seconds": round(float(scene.seconds), 3),
                "variant": scene.variant,
                "elements": [
                    {
                        "kind": element.kind,
                        "at": list(element.at),
                        "size": element.size,
                        "values": list(element.values),
                        "number": element.number,
                    }
                    for element in scene.elements
                ],
            }
            for scene in spec.scenes
        ],
    }
