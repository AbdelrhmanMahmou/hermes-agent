"""What he acted on, and what he scrolled past - the two signals that actually exist.

A bot has no read receipt and no click tracking: Telegram and WhatsApp tell it nothing about whether
a message was opened, and this brief does not wrap its links, so a click is invisible too. What is
real is what he writes back. A brief that goes out and is answered leaves a trace: the thing he
mentions was worth sending, and the rest of that same brief was passed over. That is the signal this
module keeps, plus the words he says out loud ("more of this", "not that"), and nothing else. When
there is no reply at all, nothing is learned - silence is not evidence about any single item.
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

MAX_ABS = 1.0
EXPLICIT = 0.5
HIT = 0.3
PASSED = 0.05
DECAY = 0.98
MAX_KEYS = 60
SOURCE_GAIN, TAG_GAIN, TERM_GAIN = 0.5, 0.4, 0.7
BONUS_MIN, BONUS_MAX = -0.6, 0.9
_STOP = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "your", "you", "are", "was", "not",
    "free", "game", "games", "edition", "store", "on", "of", "in", "to", "a", "an",
})


def normalize(term: str) -> str:
    """A term as it is stored: lower case, one space, punctuation gone."""
    text = re.sub(r"[^\w\u0600-\u06FF]+", " ", str(term or "").lower())
    return " ".join(text.split())


def words(title: str) -> tuple[str, ...]:
    """The words of a title worth matching on: no stop words, no one- and two-letter noise."""
    return tuple(word for word in normalize(title).split() if len(word) > 2 and word not in _STOP)


def empty() -> dict[str, float]:
    return {}


def _bump(weights: dict[str, float], key: str, delta: float) -> None:
    value = max(-MAX_ABS, min(MAX_ABS, float(weights.get(key) or 0.0) + delta))
    if abs(value) < 0.01:
        weights.pop(key, None)
    else:
        weights[key] = round(value, 4)


def decay(weights: dict[str, float]) -> dict[str, float]:
    """Yesterday's interest is worth slightly less today: a taste that fades beats one frozen."""
    faded = {key: round(value * DECAY, 4) for key, value in weights.items() if abs(value * DECAY) >= 0.01}
    return dict(sorted(faded.items(), key=lambda pair: abs(pair[1]), reverse=True)[:MAX_KEYS])


def remember(weights: dict[str, float], term: str, polarity: str) -> dict[str, float]:
    """An explicit "more of this" / "less of this", in his own words."""
    key = f"term:{normalize(term)}"
    if len(key) <= len("term:"):
        return weights
    _bump(weights, key, EXPLICIT if polarity == "more" else -EXPLICIT)
    return weights


def learned(weights: dict[str, float], item) -> tuple[float, tuple[str, ...]]:
    """How much this person's own history raises or lowers one item, and which keys did it."""
    total = 0.0
    keys: list[str] = []
    for name, gain in ((f"source:{item.source}", SOURCE_GAIN), (f"tag:{item.tags[0] if item.tags else ''}", TAG_GAIN)):
        value = float(weights.get(name) or 0.0)
        if value:
            total += value * gain
            keys.append(name)
    haystack = " ".join(words(item.title))
    for key, value in weights.items():
        if key.startswith("term:") and key[len("term:"):] in haystack:
            total += value * TERM_GAIN
            keys.append(key)
    return max(BONUS_MIN, min(BONUS_MAX, total)), tuple(keys)


def mentioned(weights: dict[str, float], item, text: str) -> bool:
    """Whether a message he wrote names this item - the one engagement signal a bot really has."""
    haystack = normalize(text)
    if not haystack:
        return False
    if normalize(item.title) and normalize(item.title) in haystack:
        return True
    tokens = [word for word in words(item.title) if len(word) > 3]
    return any(token in haystack for token in tokens)


def settle(weights: dict[str, float], items: Iterable, replies: list[str]) -> tuple[dict[str, float], tuple[str, ...]]:
    """Learn from one delivered brief and the messages that came after it.

    A mention lifts the item's words, its source and its tag; the items in the same brief that were
    not mentioned give a weak negative, because a reply is the only evidence that the brief was read
    at all. No reply means no learning: silence says nothing about any single item.
    """
    items = list(items)
    if not items or not replies:
        return weights, ()
    text = "\n".join(replies)
    hits = 0
    passed: list[str] = []
    for item in items:
        if mentioned(weights, item, text):
            hits += 1
            for word in words(item.title)[:4]:
                _bump(weights, f"term:{word}", HIT)
            _bump(weights, f"source:{item.source}", HIT / 2)
            if item.tags:
                _bump(weights, f"tag:{item.tags[0]}", HIT / 2)
        elif hits:
            _bump(weights, f"source:{item.source}", -PASSED)
            passed.append(item.key)
    return weights, tuple(passed)


def positives(weights: dict[str, float], limit: int = 8) -> tuple[str, ...]:
    """The terms he showed interest in, for the one judgement prompt that may use them."""
    terms = [key[len("term:"):] for key, value in weights.items() if key.startswith("term:") and value > 0]
    return tuple(sorted(terms, key=lambda term: -weights[f"term:{term}"])[:limit])


def describe(weights: dict[str, float]) -> Optional[str]:
    """A short, honest account of what has been learned, for the status answer."""
    positive = [key for key, value in weights.items() if value > 0]
    negative = [key for key, value in weights.items() if value < 0]
    if not positive and not negative:
        return None
    return f"+{len(positive)} / -{len(negative)}"
