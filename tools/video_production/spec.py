"""What a video is, as data.

A spec is deliberately boring: a size, a rate, a list of scenes with a duration and some
text, a palette, and where the logo and the voiceover are. Everything the renderer does is a
function of this, which is what makes a render reproducible and reviewable before it runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

FRAME_WIDTH = 1080
FRAME_HEIGHT = 1920
FPS = 30


@dataclass
class TextBlock:
    text: str
    size: int = 72
    color: tuple[int, int, int] = (255, 255, 255)
    align: str = "right"  # "right" | "left" | "center"
    weight: str = "regular"  # recorded for the report; the font file decides the real weight


@dataclass
class Element:
    """One drawn thing on a card, with its own place and its own window of the scene.

    ``kind`` picks the shape (see :mod:`tools.video_production.draw`); ``at`` is the centre as
    a fraction of the frame, ``size`` a fraction of the frame width, and ``start``/``span`` say
    when inside the scene it draws itself. Nothing here invents content: a counter shows a
    number the caller passes, and a chart shows values the caller passes.
    """
    kind: str = "rule"
    at: tuple[float, float] = (0.5, 0.72)
    size: float = 0.30
    start: float = 0.08
    span: float = 0.45
    values: list[float] = field(default_factory=list)
    number: float = 0.0
    label: str = ""
    colour: Optional[tuple[int, int, int]] = None
    from_right: bool = True


@dataclass
class Scene:
    """One card on screen: a background, an optional accent, and lines of text."""
    blocks: list[TextBlock] = field(default_factory=list)
    seconds: float = 3.0
    accent: tuple[int, int, int] = (0, 209, 178)
    background: tuple[int, int, int] = (12, 14, 18)
    card: bool = True
    # Which of the card layouts this scene uses. A video where every card is the same box with
    # different words reads as static even while the text changes; the variant moves the box,
    # the rule and the type so consecutive cards look like different frames.
    variant: int = 0
    elements: list[Element] = field(default_factory=list)


@dataclass
class Palette:
    background: tuple[int, int, int] = (12, 14, 18)
    text: tuple[int, int, int] = (245, 246, 248)
    accent: tuple[int, int, int] = (0, 209, 178)
    muted: tuple[int, int, int] = (150, 158, 170)


@dataclass
class VideoSpec:
    scenes: list[Scene] = field(default_factory=list)
    width: int = FRAME_WIDTH
    height: int = FRAME_HEIGHT
    fps: int = FPS
    palette: Palette = field(default_factory=Palette)
    logo_path: Optional[str] = None
    # Fonts come from the asset store when he names one; empty means the design's own fallback.
    arabic_font_path: Optional[str] = None
    latin_font_path: Optional[str] = None
    outro_frames: int = 0  # pre-rendered outro sequence, counted in frames
    outro_dir: Optional[str] = None
    voiceover_path: Optional[str] = None
    music: bool = True
    sfx: bool = True
    total_seconds: Optional[float] = None  # when set, the video is cut to exactly this

    def scene_frames(self) -> list[int]:
        """Frames each scene owns, largest-remainder so the sum is exact."""
        weights = [max(0.0, float(scene.seconds)) for scene in self.scenes]
        total = sum(weights)
        if total <= 0 or not weights:
            return []
        budget = self.body_frames
        exact = [weight / total * budget for weight in weights]
        counts = [int(value) for value in exact]
        remainder = budget - sum(counts)
        order = sorted(range(len(exact)), key=lambda i: exact[i] - counts[i], reverse=True)
        for index in order[:remainder]:
            counts[index] += 1
        return counts

    @property
    def body_frames(self) -> int:
        """Frames the scenes own: everything except the outro."""
        if self.total_seconds:
            return max(1, round(self.total_seconds * self.fps) - self.outro_frames)
        return max(1, round(sum(max(0.0, s.seconds) for s in self.scenes) * self.fps))

    @property
    def total_frames(self) -> int:
        return self.body_frames + self.outro_frames

    @property
    def duration(self) -> float:
        return self.total_frames / float(self.fps)

    def output_dir(self, base: Path) -> Path:
        return Path(base)
