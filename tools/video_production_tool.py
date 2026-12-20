"""``video_produce``: a vertical video composed from one sentence and the user's own assets.

Hermes already has ``video_generate``, which asks a hosted model to invent a clip. This is the
other job: it composes the video on this machine from what the user already gave us - his logo,
his fonts, his voiceover - and stops rather than substituting anything. A missing logo, a font
that is not installed, a number nobody supplied: each one ends in a refusal that names it,
because a plausible invention is worse than no video.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from tools.registry import registry, tool_error

VIDEO_PRODUCE_SCHEMA: dict[str, Any] = {
    "name": "video_produce",
    "description": (
        "Make a vertical video from one sentence and his own assets. "
        "1080x1920, built only from what he already gave - his logo, fonts and voiceover. "
        "Example request: "
        "'اعمل فيديو عن نمو المبيعات بلوجو C2Z لمدة 30 ثانية'. "
        "Assets are looked up by the name he said; register a file he just sent with `assets` "
        "first. If a named asset, a font or the duration is missing, nothing is rendered: the "
        "result comes back ok=false with the missing piece named in `notes`, and you ask him "
        "for it. Never invent an asset, a figure or a caption to fill the gap, and never "
        "substitute a different logo or font."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "request": {
                "type": "string",
                "description": "His sentence, as he said it, in Arabic or English.",
            },
            "seconds": {
                "type": "number",
                "description": "Duration in seconds. Omit when he said it in the sentence.",
            },
            "assets": {
                "type": "array",
                "description": (
                    "Files he just gave, to store before rendering: a logo, a font file or a "
                    "voiceover recording. Each one needs a path on this machine and the name he "
                    "called it, so the sentence can find it again."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string", "description": "Path to the file."},
                        "name": {"type": "string", "description": "The name he used for it."},
                        "kind": {
                            "type": "string",
                            "enum": ["logo", "font", "voiceover", "image", "music", "other"],
                            "description": "What the file is.",
                        },
                    },
                    "required": ["path"],
                },
            },
            "scenes": {
                "type": "array",
                "description": (
                    "Optional cards, in order, for a video longer than a few seconds: one short "
                    "line of text each. Without this the whole video is one card, which is fine "
                    "for a title sting and dull for twenty seconds. Durations split evenly unless "
                    "a scene carries its own `seconds`. Use his words only - do not write claims "
                    "or numbers he did not give."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "The line on this card."},
                        "seconds": {"type": "number", "description": "How long it stays."},
                    },
                    "required": ["text"],
                },
            },
            "output_dir": {
                "type": "string",
                "description": "Where to write the video. Defaults to <hermes home>/videos/<timestamp>.",
            },
        },
        "required": ["request"],
    },
}


def check_video_production_requirements() -> bool:
    """Advertise the tool only where a render can actually finish: ffmpeg and ffprobe on PATH."""
    from tools.video_production import assemble

    return all(assemble.available().values())


def video_produce_tool(request: str, seconds: Optional[float] = None,
                       assets: Optional[list[dict[str, Any]]] = None,
                       scenes: Optional[list[dict[str, Any]]] = None,
                       output_dir: str = "") -> str:
    """Store any new assets, then render - or refuse and say exactly what is missing."""
    from hermes_constants import get_hermes_home
    from tools.video_production import assets as asset_store
    from tools.video_production import pipeline

    sentence = (request or "").strip()
    if not sentence:
        return tool_error("محتاج جملة واحدة تقول الفيديو عن إيه.")

    store = asset_store.AssetStore()
    for item in assets or []:
        path = str((item or {}).get("path") or "").strip()
        if not path or not Path(path).is_file():
            return tool_error(f"ملف الأصل مش موجود على الجهاز: {path or '(من غير مسار)'}")
        store.add(Path(path), kind=str(item.get("kind") or "other"),
                  name=str(item.get("name") or Path(path).stem),
                  source=str(item.get("source") or "given in this conversation"))

    out = Path(output_dir) if output_dir else (
        Path(get_hermes_home()) / "videos" / time.strftime("%Y%m%d-%H%M%S"))
    if scenes:
        spec = _spec_with_scenes(sentence, scenes, store, seconds)
        report = pipeline.produce(spec, out)
    else:
        report = pipeline.produce_from_brief(sentence, out, store=store, seconds=seconds)
    payload = report.to_dict()
    payload["success"] = bool(report.ok)
    if not report.ok:
        payload["ask_him"] = (
            "الرندر ماحصلش. قول له بالحرف الناقص اللي في notes واسأله عليه — متخترعش بديل."
        )
    return json.dumps(payload, ensure_ascii=False)


def _spec_with_scenes(sentence: str, scenes: list[dict[str, Any]], store, seconds: Optional[float]):
    """One card per entry, with the assets the sentence named and no text nobody asked for."""
    from tools.video_production import brief as brief_mod
    from tools.video_production import pipeline
    from tools.video_production.spec import Palette, Scene, TextBlock, VideoSpec

    parsed = brief_mod.read(sentence, store)
    base = brief_mod.to_spec(parsed, seconds=seconds)  # resolves assets, or refuses here
    palette = base.palette or Palette()
    texts = [(str((item or {}).get("text") or "").strip(), (item or {}).get("seconds"))
             for item in scenes]
    texts = [(text, span) for text, span in texts if text]
    if not texts:
        return base
    total = float(base.total_seconds or 0.0) or float(seconds or 0.0)
    measured: list[float] = []
    if base.voiceover_path and any(span is None for _text, span in texts):
        measured = pipeline.voiceover_seconds(Path(base.voiceover_path), len(texts))
        if measured:
            total = sum(measured)
    given = sum(float(span) for _text, span in texts if span)
    share = max(0.5, (total - given) / max(1, sum(1 for _text, span in texts if not span)))
    measured_at = 0
    spans: list[float] = []
    for _text, span in texts:
        if span:
            spans.append(float(span))
        elif measured:
            spans.append(measured[measured_at])
            measured_at += 1
        else:
            spans.append(share)
    built = [
        Scene(blocks=[TextBlock(text, size=84, color=palette.text, align="right")],
              seconds=span, accent=palette.accent, background=palette.background,
              variant=index)
        for index, ((text, _given), span) in enumerate(zip(texts, spans))
    ]
    return VideoSpec(
        scenes=built, palette=palette, total_seconds=total or sum(s.seconds for s in built),
        logo_path=base.logo_path, voiceover_path=base.voiceover_path,
        arabic_font_path=base.arabic_font_path, latin_font_path=base.latin_font_path,
    )


registry.register(
    name="video_produce",
    toolset="video_production",
    schema=VIDEO_PRODUCE_SCHEMA,
    handler=lambda args, **kw: video_produce_tool(
        request=args.get("request", ""),
        seconds=args.get("seconds"),
        assets=args.get("assets"),
        scenes=args.get("scenes"),
        output_dir=args.get("output_dir", "")),
    check_fn=check_video_production_requirements,
    emoji="🎬",
    execution_timeout=1800.0,
    max_result_size_chars=4000,
)
