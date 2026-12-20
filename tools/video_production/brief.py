"""A sentence becomes a spec - without inventing anything it was not told.

He says "اعمل فيديو عن كذا، بلوجو C2Z، 30 ثانية". Nothing in that is a schema, so this module
reads it the way a careful person would: pull out what he named, look each one up in the asset
store, and keep a list of what is still unknown.

The hard rule, and the reason this is not a smarter parser: **anything not established is a
question, not a default**. A logo he named but we do not have stops the render. A number the
engine needs and was not given is asked for. Only things he did not mention at all fall back to
the engine's own look - a background colour nobody asked about is a design choice, not a claim
about his business.

This is deliberately rule-based and therefore limited: it reads Arabic and English phrasing
around a small vocabulary. A caller that wants precision can pass a spec directly, and the
engine treats both the same way once the spec exists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from tools.video_production import assets
from tools.video_production.spec import Palette, Scene, TextBlock, VideoSpec

# Words that introduce a named asset. The token after one of these is a name, not prose.
_LOGO_WORDS = ("لوجو", "شعار", "logo")
_FONT_WORDS = ("خط", "فونت", "font")
_AUDIO_WORDS = ("تسجيل", "صوت", "فويس", "voiceover", "recording")
_VIDEO_WORDS = ("فيديو سابق", "الفيديو القديم", "previous video", "earlier video")
_ASSET_WORDS = _LOGO_WORDS + _FONT_WORDS + _AUDIO_WORDS + _VIDEO_WORDS
_TOPIC_WORDS = ("عن", "حول", "about")
_COLOR_WORDS = ("لون", "color", "colour")

_DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(ثانية|ثواني|ثانيه|ثوان|sec|second|seconds|دقيقة|دقيقه|دقايق|دقائق|min|minute|minutes)")
_HEX_RE = re.compile(r"#([0-9a-fA-F]{6})\b")
_NAMED_COLORS = {
    "اسود": (12, 14, 18), "أسود": (12, 14, 18), "black": (12, 14, 18),
    "ابيض": (245, 246, 248), "أبيض": (245, 246, 248), "white": (245, 246, 248),
    "اخضر": (0, 209, 178), "أخضر": (0, 209, 178), "green": (0, 209, 178),
    "ازرق": (58, 134, 255), "أزرق": (58, 134, 255), "blue": (58, 134, 255),
    "احمر": (232, 74, 74), "أحمر": (232, 74, 74), "red": (232, 74, 74),
}
_STOP = {"و", "مع", "ب", "في", "على", "علي", "من", "،", ",", ".", "بس", "كمان", "لمدة", "لمده", "for"}
# Arabic glues its prepositions to the front of a word: "بلوجو" is "ب" + "لوجو", and reading it
# as prose is how a named asset gets skipped in silence.
_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ب", "ل", "ك", "ف")


def bare(token: str) -> str:
    """A token with its leading conjunction or preposition removed, for matching."""
    word = token.strip("،,.؟!\"'").casefold()
    for prefix in _PREFIXES:
        if word.startswith(prefix) and len(word) > len(prefix) + 1:
            return word[len(prefix):]
    return word


@dataclass
class Brief:
    sentence: str = ""
    topic: str = ""
    seconds: Optional[float] = None
    logo: Optional[assets.Asset] = None
    voiceover: Optional[assets.Asset] = None
    font_arabic: Optional[assets.Asset] = None
    font_latin: Optional[assets.Asset] = None
    colors: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    named_assets: list[str] = field(default_factory=list)
    missing: list[dict[str, str]] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    facts: list[str] = field(default_factory=list)

    @property
    def ready(self) -> bool:
        return not self.missing and not self.questions

    def refusal(self) -> str:
        """One sentence he can act on, naming exactly what is missing."""
        parts: list[str] = []
        for item in self.missing:
            parts.append(f"مفيش {item['kind']} بالاسم «{item['name']}» في الأصول المحفوظة")
        parts.extend(self.questions)
        return "؛ ".join(parts)


def _after_word(tokens: list[str], index: int) -> str:
    """The name following an asset word: up to two tokens, stopping at the next keyword.

    The stop matters: in "بلوجو C2Z بصوت التعليق" the logo is C2Z, and a name that runs on into
    the next asset's keyword ("C2Z بصوت") looks for a file nobody has, then blames the user for
    a logo he did give.
    """
    name: list[str] = []
    for token in tokens[index + 1: index + 3]:
        clean = token.strip("،,.؟!\"'")
        if not clean or clean in _STOP:
            break
        if bare(clean) in _ASSET_WORDS:
            break  # the next asset starts here
        if _DURATION_RE.search(clean) or clean.replace(".", "", 1).isdigit():
            break  # a length is not part of a name
        name.append(clean)
    return " ".join(name)


def _duration(text: str) -> Optional[float]:
    match = _DURATION_RE.search(text)
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2)
    if unit in ("دقيقة", "دقيقه", "دقايق", "دقائق", "min", "minute", "minutes"):
        return value * 60.0
    return value


def _color(text: str) -> Optional[tuple[int, int, int]]:
    hex_match = _HEX_RE.search(text)
    if hex_match:
        value = hex_match.group(1)
        return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    lowered = text.casefold()
    for name, rgb in _NAMED_COLORS.items():
        if name in lowered:
            return rgb
    return None


def _scan_assets(brief: Brief, tokens: list[str], store: assets.AssetStore) -> None:
    """Look up every asset the sentence names, in the order it names them."""
    for index, token in enumerate(tokens):
        word = bare(token)
        if word in _LOGO_WORDS:
            name = _after_word(tokens, index)
            if name:
                brief.named_assets.append(name)
                brief.logo = _resolve(brief, store, name, "logo", "logo")
        elif word in _FONT_WORDS:
            name = _after_word(tokens, index)
            if name:
                brief.named_assets.append(name)
                asset = _resolve(brief, store, name, "font", "font_arabic")
                if asset is not None:
                    brief.font_arabic = asset
                    brief.font_latin = asset
        elif word in _AUDIO_WORDS:
            name = _after_word(tokens, index)
            if name:
                brief.named_assets.append(name)
                brief.voiceover = _resolve(brief, store, name, "audio", "voiceover")
        elif " ".join(tokens[index:index + 2]).casefold() in _VIDEO_WORDS:
            name = _after_word(tokens, index + 1)
            if name:
                brief.named_assets.append(name)
                _resolve(brief, store, name, "video", "video")


def _read_topic(tokens: list[str]) -> str:
    """The words after the topic word, up to the next asset, stop word or length."""
    for index, token in enumerate(tokens):
        word = token.strip("،,.؟!\"'")
        if word in _TOPIC_WORDS and index + 1 < len(tokens):
            topic_tokens: list[str] = []
            for follow in tokens[index + 1:]:
                stripped = follow.strip("،,.؟!\"'")
                if bare(stripped) in _LOGO_WORDS + _FONT_WORDS + _AUDIO_WORDS:
                    break  # an asset starts here; the topic ends before it
                if stripped.casefold() in _STOP:
                    break
                if _DURATION_RE.search(stripped) or stripped.isdigit():
                    break
                topic_tokens.append(follow)
            return " ".join(topic_tokens).strip("،,. ")
    return ""


def read(sentence: str, store: Optional[assets.AssetStore] = None) -> Brief:
    """Read a plain-language request. Every named asset is looked up; a miss is recorded."""
    store = store or assets.AssetStore()
    text = " ".join(str(sentence or "").split())
    brief = Brief(sentence=text)
    tokens = text.split()

    _scan_assets(brief, tokens, store)

    brief.seconds = _duration(text)
    color = _color(text)
    if color:
        brief.colors["accent"] = color
    brief.topic = _read_topic(tokens)

    if brief.seconds is None:
        brief.questions.append("محددتش الطول: عايز الفيديو كام ثانية؟")
    if not brief.topic:
        brief.questions.append("محددتش الموضوع: الفيديو عن إيه؟")
    for number in re.findall(r"\d[\d,\.]*", text):
        brief.facts.append(number)  # his own figures, kept verbatim; nothing is filled in here
    return brief


def _resolve(brief: Brief, store: assets.AssetStore, name: str, kind: str, slot: str):
    try:
        return store.require(name, kind)
    except assets.MissingAsset as exc:
        brief.missing.append({"name": name, "kind": kind, "message": str(exc)})
        return None


def to_spec(brief: Brief, *, seconds: Optional[float] = None) -> VideoSpec:
    """The render spec, or a refusal. Never a spec with a substituted asset in it."""
    if brief.missing:
        raise assets.MissingAsset(
            brief.missing[0]["name"], brief.missing[0]["kind"],
            [item["name"] for item in brief.missing])
    if brief.questions:
        raise ValueError("؛ ".join(brief.questions))
    palette = Palette()
    if "accent" in brief.colors:
        palette = Palette(accent=brief.colors["accent"])
    # Only what he actually said goes on screen. The numbers he mentioned are kept on the brief
    # (`brief.facts`) for whoever writes the script; turning a duration into a caption would be
    # inventing content he never asked for.
    lines = [TextBlock(brief.topic, size=84, color=palette.text, align="right")]
    return VideoSpec(
        scenes=[Scene(blocks=lines, seconds=seconds or brief.seconds or 5.0,
                      accent=palette.accent, background=palette.background)],
        palette=palette,
        logo_path=brief.logo.path if brief.logo else None,
        voiceover_path=brief.voiceover.path if brief.voiceover else None,
        arabic_font_path=brief.font_arabic.path if brief.font_arabic else None,
        latin_font_path=brief.font_latin.path if brief.font_latin else None,
        total_seconds=seconds or brief.seconds,
    )
