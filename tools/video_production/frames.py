"""Drawing one frame at a time: background, card, text, logo, progress.

Every frame is a pure function of (spec, frame index), which is the property that makes the
pipeline checkable: a frame can be rendered, looked at, and re-rendered identically. Shapes
are Pillow primitives; the logo is pasted from a transparent PNG and never redrawn; text goes
through :mod:`text` so Arabic is shaped and mixed lines keep their spacing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from tools.video_production import text as text_mod
from tools.video_production.spec import Scene, VideoSpec

_MARGIN = 96


def _background(spec: VideoSpec) -> Image.Image:
    return Image.new("RGB", (spec.width, spec.height), spec.palette.background)


def _card(draw: ImageDraw.ImageDraw, spec: VideoSpec, scene: Scene) -> tuple[int, int, int, int]:
    """The rounded card a scene's text sits in; returns its box."""
    pad = _MARGIN
    top = int(spec.height * 0.30)
    bottom = int(spec.height * 0.78)
    box = (pad, top, spec.width - pad, bottom)
    draw.rounded_rectangle(box, radius=48, fill=scene.background, outline=scene.accent, width=3)
    return box


def _logo(image: Image.Image, spec: VideoSpec) -> None:
    if not spec.logo_path:
        return
    path = Path(spec.logo_path)
    if not path.exists():
        return  # a missing logo must not stop a render; the caller reports it
    logo = Image.open(path).convert("RGBA")
    target_width = int(spec.width * 0.18)
    ratio = target_width / float(logo.width or 1)
    logo = logo.resize((target_width, max(1, int(logo.height * ratio))), Image.LANCZOS)
    image.paste(logo, (_MARGIN, _MARGIN), logo)


def _progress(draw: ImageDraw.ImageDraw, spec: VideoSpec, frame: int) -> None:
    bar_height = 10
    y = spec.height - _MARGIN
    draw.rounded_rectangle((_MARGIN, y, spec.width - _MARGIN, y + bar_height), radius=5,
                           fill=spec.palette.muted)
    ratio = 0.0 if spec.total_frames <= 1 else frame / float(spec.total_frames - 1)
    width = int((spec.width - 2 * _MARGIN) * ratio)
    if width > 0:
        draw.rounded_rectangle((_MARGIN, y, _MARGIN + width, y + bar_height), radius=5,
                               fill=spec.palette.accent)


def _overrides(spec: VideoSpec) -> dict[str, str]:
    out: dict[str, str] = {}
    if spec.arabic_font_path:
        out["arabic"] = spec.arabic_font_path
    if spec.latin_font_path:
        out["latin"] = spec.latin_font_path
    return out


def _draw_blocks(draw: ImageDraw.ImageDraw, spec: VideoSpec, scene: Scene, box) -> None:
    left, top, right, bottom = box
    max_width = (right - left) - 2 * 64
    overrides = _overrides(spec)
    wrapped = [
        (block, text_mod.wrap(draw, block.text, size=block.size, max_width=max_width,
                              overrides=overrides))
        for block in scene.blocks
    ]
    # Centre the block by its ink, not by its line boxes. The line box carries the font's
    # internal leading above and below the glyphs, and centring that instead puts the text
    # visibly low in the card - measured at 36 px on a 1920-high frame before this changed.
    rows: list[tuple[object, str, text_mod.LineMetrics]] = []
    for block, lines in wrapped:
        for line in lines:
            rows.append((block, line, text_mod.metrics(draw, line, block.size, overrides)))
    if not rows:
        return
    total_height = sum(found.height for _block, _line, found in rows)
    total_height += sum(int(_block.size * 0.45) for _block, _line, _found in rows[1:])
    y = top + max(0, (bottom - top - total_height) // 2)
    for index, (block, line, found) in enumerate(rows):
        if index:
            y += int(block.size * 0.45)
        if y + found.height > bottom - 48:
            return  # the card is full; a render never draws past its card
        if block.align == "center":
            x = left + (right - left - found.width) // 2
            text_mod.draw_line(draw, line, xy=(x, y), size=block.size, fill=block.color,
                               ink_top=y, overrides=overrides)
        else:
            anchor_right = block.align == "right"
            text_mod.draw_line(draw, line, xy=(left + 64, y), size=block.size, fill=block.color,
                               anchor_right=anchor_right, align_right_at=right - 64,
                               ink_top=y, overrides=overrides)
        y += found.height


def render_frame(spec: VideoSpec, frame: int) -> Image.Image:
    """One frame, fully drawn. Frame indices past the body fall through to the outro."""
    image = _background(spec)
    draw = ImageDraw.Draw(image)
    counts = spec.scene_frames()
    start = 0
    for scene, count in zip(spec.scenes, counts):
        if start <= frame < start + count:
            if scene.card:
                box = _card(draw, spec, scene)
            else:
                box = (_MARGIN, int(spec.height * 0.30), spec.width - _MARGIN, int(spec.height * 0.78))
            _draw_blocks(draw, spec, scene, box)
            break
        start += count
    _logo(image, spec)
    _progress(draw, spec, frame)
    return image


def render_sequence(spec: VideoSpec, out_dir: Path, *, limit: Optional[int] = None) -> list[Path]:
    """Write one PNG per frame. Returns the paths in order.

    The outro is copied in, not redrawn: it is a pre-rendered sequence by definition.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    body = spec.body_frames if limit is None else min(limit, spec.body_frames)
    for frame in range(body):
        path = out_dir / f"frame_{frame:05d}.png"
        render_frame(spec, frame).save(path, format="PNG", optimize=False)
        paths.append(path)
    if spec.outro_dir and spec.outro_frames and limit is None:
        outro = sorted(Path(spec.outro_dir).glob("*.png"))[: spec.outro_frames]
        for offset, source in enumerate(outro):
            target = out_dir / f"frame_{body + offset:05d}.png"
            target.write_bytes(source.read_bytes())
            paths.append(target)
    return paths
