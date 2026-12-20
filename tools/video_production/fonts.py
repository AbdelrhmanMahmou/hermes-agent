"""Which font draws which script.

A frame mixes Arabic and Latin in one line, and one font rarely covers both well. So text is
split into runs by character class and each run is drawn in the font that owns that script.

The named fonts are the ones the design calls for (Cairo or IBM Plex Sans Arabic for Arabic,
Inter for Latin). They are not bundled: a host that has them gets them, and a host that does
not gets a discovered font that covers the script, because a missing font must not turn into
missing text. :func:`describe` says which font was actually used, so a render can report it
rather than pretending.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

ARABIC_PREFERRED = ("Cairo", "IBM Plex Sans Arabic", "Noto Sans Arabic", "Noto Kufi Arabic", "Amiri")
LATIN_PREFERRED = ("Inter", "DejaVu Sans", "Noto Sans", "Liberation Sans")
# Characters that belong to the Arabic script block: drawn with the Arabic font, and part of an
# RTL run when shaping.
_ARABIC_RANGES = ((0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF))


def is_arabic(char: str) -> bool:
    code = ord(char)
    return any(low <= code <= high for low, high in _ARABIC_RANGES)


@dataclass(frozen=True)
class FontChoice:
    path: str
    name: str
    script: str  # "arabic" | "latin"
    preferred: bool  # True when this is one of the design's named fonts


def _fontconfig(name: str) -> Optional[str]:
    """The file fontconfig resolves *name* to, or None when it is not installed."""
    try:
        out = subprocess.run(
            ["fc-match", "-f", "%{file}\t%{family}", name],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5, check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not out:
        return None
    path, _, family = out.partition("\t")
    # fc-match always answers: a miss comes back as the default font, so the family must match.
    if name.split()[0].lower() not in family.lower():
        return None
    return path or None


def path_for(script: str, override: Optional[str] = None) -> str:
    """The file to draw *script* with: his font when he named one, else the design's choice.

    An override that does not exist is an error, not a reason to fall back: a font he asked for
    and we cannot open must stop the render rather than silently become a different font.
    """
    if override:
        if not Path(override).is_file():
            raise FileNotFoundError(f"الخط المطلوب مش موجود على القرص: {override}")
        return override
    return resolve(script).path


@lru_cache(maxsize=8)
def resolve(script: str) -> FontChoice:
    """The font for *script*, preferring the design's names and falling back to what exists."""
    preferred = ARABIC_PREFERRED if script == "arabic" else LATIN_PREFERRED
    for name in preferred:
        path = _fontconfig(name)
        if path and Path(path).exists():
            return FontChoice(path=path, name=name, script=script, preferred=name in (
                ARABIC_PREFERRED[:2] if script == "arabic" else LATIN_PREFERRED[:1]))
    raise FileNotFoundError(
        f"no font found for {script}; install one of {preferred} or set a path in the spec")


def runs(text: str) -> list[tuple[str, str]]:
    """Split text into ``(script, chunk)`` runs, in visual order, keeping spaces with a run.

    A space joins the run before it: it is drawn in that run's font, which keeps the gap the
    same size on both sides of a script change.
    """
    out: list[tuple[str, list[str]]] = []
    for char in str(text or ""):
        script = "arabic" if is_arabic(char) else "latin"
        if char.isspace():
            if out:
                out[-1][1].append(char)
            else:
                out.append((script, [char]))
            continue
        if out and out[-1][0] == script:
            out[-1][1].append(char)
        else:
            out.append((script, [char]))
    return [(script, "".join(chars)) for script, chars in out if "".join(chars)]


def describe() -> dict[str, dict[str, str]]:
    """What each script would be drawn with right now - for a report, not for drawing."""
    out: dict[str, dict[str, str]] = {}
    for script in ("arabic", "latin"):
        try:
            choice = resolve(script)
        except FileNotFoundError as exc:
            out[script] = {"error": str(exc)}
            continue
        out[script] = {"font": choice.name, "path": choice.path,
                       "preferred": "yes" if choice.preferred else "no (fallback)"}
    return out
