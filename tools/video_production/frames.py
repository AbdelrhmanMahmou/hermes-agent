"""Drawing one frame at a time: background, card, text, logo, progress.

Every frame is a pure function of (spec, frame index), which is the property that makes the
pipeline checkable: a frame can be rendered, looked at, and re-rendered identically. Shapes
are Pillow primitives; the logo is pasted from a transparent PNG and never redrawn; text goes
through :mod:`text` so Arabic is shaped and mixed lines keep their spacing.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw

from tools.video_production import draw as draw_mod
from tools.video_production import motion
from tools.video_production import text as text_mod
from tools.video_production.spec import Element, Scene, VideoSpec

_MARGIN = 96


ease_out = motion.ease_out
ease_in_out = motion.ease_in_out


def _background(spec: VideoSpec) -> Image.Image:
    return Image.new("RGB", (spec.width, spec.height), spec.palette.background)


# Where each layout puts the card: (top, bottom) as a fraction of the frame height, and the
# corner radius. Three layouts, cycled by scene index unless the scene names one.
_LAYOUTS = (
    (0.30, 0.78, 48),
    (0.18, 0.58, 20),
    (0.44, 0.90, 96),
)


def _card(draw: ImageDraw.ImageDraw, spec: VideoSpec, scene: Scene) -> tuple[int, int, int, int]:
    """The rounded card a scene's text sits in; returns its box."""
    pad = _MARGIN
    top_fraction, bottom_fraction, radius = _LAYOUTS[scene.variant % len(_LAYOUTS)]
    top = int(spec.height * top_fraction)
    bottom = int(spec.height * bottom_fraction)
    box = (pad, top, spec.width - pad, bottom)
    draw.rounded_rectangle(box, radius=radius, fill=scene.background, outline=scene.accent, width=3)
    if scene.variant % len(_LAYOUTS) == 1:
        # a short accent rule above the text, so the eye lands where the line starts
        rule_y = top - 42
        draw.rounded_rectangle((spec.width - pad - 220, rule_y, spec.width - pad, rule_y + 12),
                               radius=6, fill=scene.accent)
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


def _draw_blocks(draw: ImageDraw.ImageDraw, spec: VideoSpec, scene: Scene, box,
                 progress: float = 1.0) -> None:
    """Draw the scene's lines, revealing them one after another as *progress* runs 0 to 1."""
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
        # each line arrives on its own beat: a stagger, then an ease, then it holds
        reveal = 1.0 if progress >= 1.0 else ease_out((progress - index * 0.09) / 0.34)
        if reveal <= 0.0:
            continue
        alpha = round(255 * reveal)
        lift = round((1.0 - reveal) * 30)
        fill = tuple(block.color) + (alpha,)
        if y + found.height > bottom - 48:
            return  # the card is full; a render never draws past its card
        if block.align == "center":
            x = left + (right - left - found.width) // 2
            text_mod.draw_line(draw, line, xy=(x, y + lift), size=block.size, fill=fill,
                               ink_top=y + lift, overrides=overrides)
        else:
            anchor_right = block.align == "right"
            text_mod.draw_line(draw, line, xy=(left + 64, y + lift), size=block.size, fill=fill,
                               anchor_right=anchor_right, align_right_at=right - 64,
                               ink_top=y + lift, overrides=overrides)
        y += found.height


@dataclass(frozen=True)
class _Placement:
    """Where one element sits in this frame, and how far into its own animation it is."""

    cx: float
    cy: float
    width: float
    height: float
    colour: tuple
    reached: float


def _draw_stroke(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    path = [(box.cx - box.width / 2, box.cy + box.height / 3),
            (box.cx - box.width / 6, box.cy - box.height / 4),
            (box.cx + box.width / 6, box.cy + box.height / 6),
            (box.cx + box.width / 2, box.cy - box.height / 3)]
    draw_mod.stroke(draw, path, box.reached, box.colour, width=max(4, int(spec.width * 0.008)))


def _draw_arrow(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    draw_mod.arrow(draw, (box.cx - box.width / 2, box.cy + box.height / 3),
                   (box.cx + box.width / 2, box.cy - box.height / 3),
                   box.reached, box.colour, width=max(4, int(spec.width * 0.008)),
                   head=spec.width * 0.035)


def _draw_rule(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    draw_mod.rule(draw, box.cy, box.cx - box.width / 2, box.cx + box.width / 2, box.reached,
                  box.colour, width=max(4, int(spec.width * 0.010)),
                  from_right=element.from_right)


def _draw_bars(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    draw_mod.bars(draw, (box.cx - box.width / 2, box.cy - box.height / 2,
                         box.cx + box.width / 2, box.cy + box.height / 2),
                  element.values or [1.0], box.reached, box.colour)


def _draw_ring(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    draw_mod.ring(draw, (box.cx, box.cy), box.width / 2, box.reached, box.colour,
                  width=max(4, int(spec.width * 0.010)))


def _draw_frame(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    draw_mod.frame(draw, (box.cx - box.width / 2, box.cy - box.height / 2,
                          box.cx + box.width / 2, box.cy + box.height / 2),
                   box.reached, box.colour, width=max(4, int(spec.width * 0.008)))


def _draw_tick(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    draw_mod.tick(draw, (box.cx, box.cy), box.width, box.reached, box.colour,
                  width=max(6, int(spec.width * 0.012)))


def _draw_counter(draw, spec: VideoSpec, element: Element, box: _Placement) -> None:
    shown = draw_mod.counter(element.number, box.reached)
    text_mod.draw_line(draw, shown, xy=(box.cx, box.cy), size=int(spec.width * 0.16),
                       fill=box.colour, ink_top=int(box.cy - spec.width * 0.08),
                       overrides=_overrides(spec))
    if element.label:
        text_mod.draw_line(draw, element.label, xy=(box.cx, box.cy),
                           size=int(spec.width * 0.045), fill=box.colour,
                           ink_top=int(box.cy + spec.width * 0.10), overrides=_overrides(spec))


# kind -> the primitive that draws it. A new shape is one row here and one function above;
# nothing else in the module has to learn about it.
_ELEMENT_DRAWERS = {
    "stroke": _draw_stroke,
    "arrow": _draw_arrow,
    "rule": _draw_rule,
    "bars": _draw_bars,
    "ring": _draw_ring,
    "frame": _draw_frame,
    "tick": _draw_tick,
    "counter": _draw_counter,
}


def _draw_element(draw: ImageDraw.ImageDraw, spec: VideoSpec, scene: Scene, element: Element,
                  progress: float) -> None:
    """Draw one element at its own point in its own animation."""
    reached = motion.ease_out(motion.local(progress, element.start, element.span))
    if reached <= 0:
        return
    drawer = _ELEMENT_DRAWERS.get(element.kind)
    if drawer is None:
        return
    drawer(draw, spec, element,
           _Placement(cx=element.at[0] * spec.width, cy=element.at[1] * spec.height,
                      width=element.size * spec.width, height=element.size * spec.width,
                      colour=tuple(element.colour or scene.accent) + (255,), reached=reached))

def _scene_layer(spec: VideoSpec, scene: Scene, box, progress: float) -> Image.Image:
    """One scene's card, rule and text on a transparent layer, part-drawn for this frame."""
    layer = Image.new("RGBA", (spec.width, spec.height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    if scene.card:
        _top, _bottom, radius = _LAYOUTS[scene.variant % len(_LAYOUTS)]
        grow = ease_out(progress / 0.30)
        # the card opens from a slightly tighter box, so it arrives instead of appearing
        shrink = int((1.0 - grow) * 26)
        opened = (box[0] + shrink, box[1] + shrink, box[2] - shrink, box[3] - shrink)
        draw.rounded_rectangle(opened, radius=radius, fill=tuple(scene.background) + (255,),
                               outline=tuple(scene.accent) + (int(255 * grow),), width=3)
        if scene.variant % len(_LAYOUTS) == 1:
            # the rule draws on from the right, the way a pen would lay it down
            rule_full = 220
            drawn = int(rule_full * ease_out((progress - 0.15) / 0.45))
            if drawn > 0:
                rule_y = opened[1] - 42
                draw.rounded_rectangle((spec.width - _MARGIN - drawn, rule_y,
                                        spec.width - _MARGIN, rule_y + 12),
                                       radius=6, fill=tuple(scene.accent) + (255,))
        elif scene.variant % len(_LAYOUTS) == 2:
            # a bar that wipes down the left edge of the card
            wipe = ease_out((progress - 0.10) / 0.55)
            if wipe > 0:
                height = int((opened[3] - opened[1]) * wipe)
                draw.rounded_rectangle((opened[0] - 18, opened[1], opened[0] - 6, opened[1] + height),
                                       radius=6, fill=tuple(scene.accent) + (255,))
    _draw_blocks(draw, spec, scene, box, progress=min(1.0, progress / 0.55))
    for element in scene.elements:
        _draw_element(draw, spec, scene, element, progress)
    return layer


def render_frame(spec: VideoSpec, frame: int) -> Image.Image:
    """One frame, fully drawn. Frame indices past the body fall through to the outro.

    Nothing here is a still with text swapped: the card opens, the rule draws on, the lines
    arrive one after another, the whole block slides in and settles, and it keeps drifting a
    little while it holds. All of it is arithmetic on ``frame``, which is why a scrub two
    seconds apart never lands on two identical pictures.
    """
    image = _background(spec).convert("RGBA")
    counts = spec.scene_frames()
    start = 0
    for index, (scene, count) in enumerate(zip(spec.scenes, counts)):
        if scene.variant == 0:
            scene = replace(scene, variant=index)
        if start <= frame < start + count:
            local = frame - start
            span = max(1, count - 1)
            progress = local / float(span)
            if scene.card:
                box = (_MARGIN, int(spec.height * _LAYOUTS[scene.variant % len(_LAYOUTS)][0]),
                       spec.width - _MARGIN,
                       int(spec.height * _LAYOUTS[scene.variant % len(_LAYOUTS)][1]))
            else:
                box = (_MARGIN, int(spec.height * 0.30), spec.width - _MARGIN, int(spec.height * 0.78))
            layer = _scene_layer(spec, scene, box, progress)

            # in: slides from the right and fades up. out: slides left and fades down, so a
            # scene change carries movement rather than cutting.
            enter = ease_out(local / max(1.0, spec.fps * 0.45))
            leaving = 0.0 if index == len(spec.scenes) - 1 else ease_in_out(
                max(0.0, (local - (count - spec.fps * 0.30)) / max(1.0, spec.fps * 0.30)))
            alpha = min(enter, 1.0 - 0.9 * leaving)
            dx = int((1.0 - enter) * 60 - leaving * 48)
            drift = int(6 * ease_in_out(progress))
            moved = Image.new("RGBA", layer.size, (0, 0, 0, 0))
            moved.paste(layer, (dx, drift))
            if alpha < 1.0:
                moved.putalpha(moved.getchannel("A").point(lambda value: int(value * alpha)))
            image = Image.alpha_composite(image, moved)
            break
        start += count
    _logo(image, spec)
    _progress(ImageDraw.Draw(image), spec, frame)
    return image.convert("RGB")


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
