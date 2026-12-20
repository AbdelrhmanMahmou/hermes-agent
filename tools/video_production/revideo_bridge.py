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

PROJECT = Path(os.environ.get("HERMES_REVIDEO_PROJECT") or (Path(__file__).parent / "revideo"))


def available() -> bool:
    """Node plus an installed project. Without both, a render would fail after the wait."""
    return bool(shutil.which("node")) and (PROJECT / "node_modules").is_dir()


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
    spec_path = PROJECT / "src" / "spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    result = subprocess.run(
        ["node", "render.mjs", out_name], cwd=str(PROJECT), capture_output=True, text=True,
        timeout=timeout, check=False)
    output = PROJECT / "output" / out_name
    if result.returncode != 0 or not output.is_file():
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-6:]
        raise RuntimeError("Revideo render failed: " + " | ".join(tail))
    return output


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
