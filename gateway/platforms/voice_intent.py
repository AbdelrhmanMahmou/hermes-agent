"""Reply register: should this turn answer in voice, in text, or text plus one copyable item?

The decision is an inference over the whole turn, not a keyword match. A voice note in keeps
voice as the register of the conversation; a request to hear something makes it voice; content
that cannot be spoken (a link, a path, a code, a table, a list of numbers) keeps text. When the
signals do not settle it, the reply mirrors how he wrote last. Never both with the same words.
"""

import logging
import re
from typing import Literal

logger = logging.getLogger(__name__)

Register = Literal["voice", "text"]

# Copyable content: it must arrive as text, because nobody can read a URL out of a voice note.
_COPYABLE = re.compile(
    r"(https?://|www\.|\b[\w.-]+/[\w./-]+|\b\d{4,}\b|```|\|.*\|)")
_SYSTEM = (
    "You choose how one reply reaches the user: as a voice note or as text.\n"
    "Read the conversation and the incoming message. Reply in the user's own register.\n"
    "Voice fits: he spoke, he asked to hear it, he is away from the screen, he wants a long\n"
    "explanation to listen to. Text fits: he is reading, copying, forwarding, or the answer is\n"
    "a link, a path, a code, a number, a table or a list. When nothing settles it, mirror how he\n"
    "wrote last: a voice note in gets a voice note out, text in gets text out.\n"
    "Answer with JSON only: {\"register\": \"voice\" or \"text\", \"why\": \"six words max\"}"
)


def has_copyable_content(text: str) -> bool:
    """Whether the reply holds something a voice cannot carry: a link, a path, a code, a table."""
    return bool(_COPYABLE.search(text or ""))


def mirror_last_turn(turns: list[dict], message_type: str = "") -> Register:
    """The deterministic fallback when no model answer is available: answer the way he wrote."""
    if (message_type or "").lower() in {"voice", "audio"}:
        return "voice"
    for turn in reversed(turns or []):
        if turn.get("role") == "user":
            return "voice" if turn.get("form") == "voice" else "text"
    return "text"


def _with_context(context: str | None, transcript: str) -> str:
    """Durable context first (what things mean), then the live turns (how he is talking)."""
    if not context:
        return transcript
    return f"{context}\n\n{transcript}"


def _transcript(turns: list[dict], current_text: str, message_type: str, busy: str | None) -> str:
    lines = []
    for turn in (turns or [])[-6:]:
        who = "user" if turn.get("role") == "user" else "assistant"
        form = turn.get("form") or "text"
        body = (turn.get("text") or "").strip().replace("\n", " ")[:400]
        lines.append(f"{who} [{form}]: {body}")
    lines.append(f"user [{message_type or 'text'}]: {(current_text or '').strip()[:600]}")
    if busy:
        lines.append(f"(the assistant is in the middle of: {busy})")
    return "\n".join(lines)


async def decide_reply_register(*, turns: list[dict], current_text: str, message_type: str = "text",
                                busy: str | None = None,
                                context: str | None = None) -> tuple[Register, str]:
    """One decision per reply, made by the model over the whole turn. ``(register, why)``.

    A failed or unparseable answer falls back to mirroring how he wrote last, so a reply is never
    blocked by this decision - it only loses the nuance.
    """
    fallback = mirror_last_turn(turns, message_type)
    try:
        from agent.auxiliary_client import async_call_llm
        response = await async_call_llm(
            task="reply_register",
            messages=[{"role": "system", "content": _SYSTEM},
                      {"role": "user", "content": _with_context(
                          context, _transcript(turns, current_text, message_type, busy))}],
            temperature=0.0, max_tokens=40)
        content = getattr(response, "content", None) or getattr(response, "text", "") or ""
        if not isinstance(content, str) and isinstance(response, dict):
            content = str(response.get("content") or "")
        match = re.search(r"\{.*\}", content, re.DOTALL)
        if match:
            import json
            data = json.loads(match.group(0))
            register = str(data.get("register", "")).strip().lower()
            if register in {"voice", "text"}:
                return register, str(data.get("why") or "model decision")
    except Exception as err:  # the decision never blocks a reply
        logger.debug("voice_intent.decide_reply_register swallowed an exception", exc_info=True)
        return fallback, f"fallback after {type(err).__name__}"
    return fallback, "fallback: no model answer"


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
