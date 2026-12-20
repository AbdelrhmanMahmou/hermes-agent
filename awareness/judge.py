"""The one place a model is allowed in, and only for what no rule can settle.

Everything the layer can settle, it settles: a reference resolves to the newest thing on the table,
a repetition picks the capability that repeats, a moment he named is the moment he meant. What is
left is a message that supports two readings at once - "remind me at 7 about the call at 9" names
two moments and only one of them is the reminder - and that is a judgement about a person's
intention, which no rule here can make.

So this is the narrow seam: one question, a handful of options, the message and the last few turns,
answered with JSON by the cheapest configured side-task model. A call that fails, times out or
answers with nothing usable settles nothing, and the caller asks him instead - a question costs him
one line, a wrong reading costs him the thing he was relying on.

The answer is cached by the question and its options, so the same message read twice in a session
is paid for once.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Callable, Optional

logger = logging.getLogger(__name__)

MAX_OPTIONS = 6
MAX_TOKENS = 60
CACHE_TTL_S = 3600.0
_CACHE: dict[tuple, tuple[float, Optional[int]]] = {}

PROMPT = """One person is talking to their assistant. Resolve one ambiguity in their message.
{question}
Options:
{options}
The conversation so far, oldest first:
{context}
The message: {message}
Answer with JSON only, nothing else: {{"pick": <option number or null>, "why": "<six words at most>"}}"""


def _context(conversation) -> str:
    """The last few turns, one line each, bounded: enough to place the message, never the whole chat."""
    lines = []
    for turn in list(conversation.turns)[-6:] if conversation is not None else []:
        text = " ".join(str(turn.text or "").split())[:200]
        lines.append(f"{turn.role}: {text}")
    return "\n".join(lines) or "(nothing yet)"


def _prompt(question: str, options: tuple[str, ...], message: str, conversation) -> str:
    listed = "\n".join(f"- {index}: {option}" for index, option in enumerate(options[:MAX_OPTIONS]))
    return PROMPT.format(question=question, options=listed, context=_context(conversation),
                         message=" ".join(str(message or "").split())[:400])


def _parse(content: str, count: int) -> Optional[int]:
    text = (content or "").strip().strip("`")
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start:end + 1])
    except ValueError:
        return None
    pick = payload.get("pick") if isinstance(payload, dict) else None
    if isinstance(pick, bool) or not isinstance(pick, int) or not 0 <= pick < count:
        return None
    return pick


def _cheap_call(messages, max_tokens: int, temperature: float):
    from agent.auxiliary_client import call_llm

    return call_llm(task="monitor", messages=messages, max_tokens=max_tokens, temperature=temperature)


def choose(
    question: str,
    options: tuple[str, ...],
    *,
    message: str = "",
    conversation=None,
    call: Optional[Callable] = None,
) -> Optional[int]:
    """The option this person meant, or None when that cannot be settled cheaply and safely."""
    options = tuple(option for option in options if str(option or "").strip())[:MAX_OPTIONS]
    if len(options) < 2:
        return None
    key = (question, options, " ".join(str(message or "").split())[:400])
    # A caller that brings its own judge is asking a fresh question: its answer is not the cached
    # one, and it must not be served a decision made for someone else's judge.
    use_cache = call is None
    cached = _CACHE.get(key) if use_cache else None
    if cached is not None and time.time() - cached[0] < CACHE_TTL_S:
        return cached[1]
    messages = [{"role": "user", "content": _prompt(question, options, message, conversation)}]
    try:
        response = (call or _cheap_call)(messages, MAX_TOKENS, 0)
        content = response.choices[0].message.content
    except Exception:  # a judgement that cannot run settles nothing; the caller asks him instead
        logger.warning("awareness: judgement call failed; asking instead of guessing", exc_info=True)
        return None
    pick = _parse(content if isinstance(content, str) else str(content or ""), len(options))
    if pick is None or not use_cache:
        return pick  # a failed judgement settles nothing, so it is not remembered as one
    if len(_CACHE) > 512:
        _CACHE.clear()
    _CACHE[key] = (time.time(), pick)
    return pick
