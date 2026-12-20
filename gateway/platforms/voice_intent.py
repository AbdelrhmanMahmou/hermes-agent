"""Reply register: should this turn answer in voice, in text, or text plus one copyable item?

The decision is an inference over the whole turn, not a keyword match. A voice note in keeps
voice as the register of the conversation; a request to hear something makes it voice; content
that cannot be spoken (a link, a path, a code, a table, a list of numbers) keeps text. When the
signals do not settle it, the reply mirrors how he wrote last. Never both with the same words.
"""

import re
from typing import Literal

Register = Literal["voice", "text"]

# Copyable content: it must arrive as text, because nobody can read a URL out of a voice note.
_COPYABLE = re.compile(
    r"(https?://|www\.|\b[\w.-]+/[\w./-]+|\b\d{4,}\b|```|\|.*\|)")
# Asking to hear it, in the words he actually uses.
_ASK_VOICE = re.compile(
    r"(قولي|قولّه|قولها|سمعني|سمّعني|بالكلام|بالصوت|صوت|مش عايز أقرا|مش عاوز أقرا|مش قادر أقرا"
    r"|مقدرش أقرا|اسمعني|أسمعني|say it|read it to me|voice reply|speak|in audio|by voice)",
    re.IGNORECASE)
# Explicitly text.
_ASK_TEXT = re.compile(r"(اكتب|بالكتابة|نص|text only|write it|in writing)", re.IGNORECASE)


def has_copyable_content(text: str) -> bool:
    """Whether the reply holds something a voice cannot carry: a link, a path, a code, a table."""
    return bool(_COPYABLE.search(text or ""))


def infer_reply_register(*, message_type: str, user_text: str = "", voice_streak: int = 0,
                         away_from_screen: bool = False, explicit_voice: bool = False,
                         explicit_text: bool = False) -> Register:
    """One decision per reply. ``voice`` means audio is the reply, ``text`` means no audio."""
    if explicit_text:
        return "text"
    if explicit_voice:
        return "voice"
    asked_voice = bool(_ASK_VOICE.search(user_text or ""))
    asked_text = bool(_ASK_TEXT.search(user_text or ""))
    if asked_text and not asked_voice:
        return "text"
    if asked_voice:
        return "voice"
    if (message_type or "").lower() in {"voice", "audio"}:
        return "voice"
    # Voice has been the register for a few turns and he is not reading: stay in it.
    if voice_streak >= 2 or (voice_streak >= 1 and away_from_screen):
        return "voice"
    return "text"


def speakable_part(text: str) -> str:
    """The words worth reading aloud; links, paths, codes and tables are left for the text item."""
    lines = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("```") or _COPYABLE.search(stripped):
            continue
        lines.append(stripped)
    return "\n".join(lines).strip()


def copyable_part(text: str) -> str:
    """The single text item that rides along with a voice reply, or '' when there is nothing."""
    kept = [line.strip() for line in (text or "").splitlines()
            if line.strip() and _COPYABLE.search(line)]
    return "\n".join(kept).strip()
