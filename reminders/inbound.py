"""Recording a prayer the speaker just confirmed, from the reply itself.

The follow-up asks "did you pray?"; a person answers "صليت" or "yes". That answer is recorded here,
straight from the inbound message, so it lands even if the turn that answers him fails or the model
is busy with something else - the store, not the transcript, is what the next question consults.

Recording is silent: the turn still runs and answers him in his own words. It only fires when an
unanswered follow-up is still recent for that speaker and the message is a short yes, so an ordinary
conversation is never mistaken for an answer.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Optional

from gateway.user_scope import GUEST, Identity, UserScope
from reminders import store as store_mod

logger = logging.getLogger(__name__)

# How long after the question a short "yes" still counts as the answer to it.
ANSWER_WINDOW = timedelta(hours=8)
MAX_ANSWER_WORDS = 4

_ARABIC_DIACRITICS = re.compile(r"[\u0617-\u061a\u064b-\u0652\u0670\u06d6-\u06ed]")
_PUNCTUATION = re.compile(r"[^\w\s\u0600-\u06ff]+", re.UNICODE)

_YES = {
    "صليت", "صليتها", "صليت خلاص", "خلصت", "اه", "أه", "ايوه", "أيوه", "ايوا", "تمام", "الحمد لله",
    "yes", "yeah", "yep", "yup", "prayed", "done", "ok", "sure",
}
_NO = {"لأ", "لا", "لسه", "لسا", "مصليتش", "مش", "no", "nope", "not", "later", "بعدين"}


def identity_for(source: Any) -> Identity:
    """The speaker the channel authenticated; the same key the reminder tool writes under."""
    platform = str(getattr(source, "platform", "") or "").split(".")[-1].lower()
    user_id = str(getattr(source, "user_id", "") or "")
    return Identity(platform, user_id or "unknown", GUEST)


def _normalize(text: str) -> str:
    cleaned = _ARABIC_DIACRITICS.sub("", text or "")
    cleaned = cleaned.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    cleaned = _PUNCTUATION.sub(" ", cleaned)
    return " ".join(cleaned.lower().split())


def classify(text: str) -> Optional[str]:
    """``"yes"``, ``"no"`` or None for a short answer; None for anything longer than a few words."""
    words = _normalize(text).split()
    if not words or len(words) > MAX_ANSWER_WORDS:
        return None
    joined = " ".join(words)
    if any(word in _YES for word in words) or joined in _YES:
        return "yes"
    if any(word in _NO for word in words) or joined in _NO:
        return "no"
    return None


def _awaiting_answer(data: dict[str, Any], now: datetime) -> Optional[dict[str, Any]]:
    """The most recent follow-up that asked a question nobody has answered yet."""
    recorded = {(entry.get("prayer"), entry.get("day")) for entry in data.get("prayer_log") or []}
    waiting = []
    for record in data.get("reminders") or []:
        if record.get("kind") != "prayer" or record.get("phase") != "followup":
            continue
        if record.get("status") != store_mod.FIRED or record.get("skipped"):
            continue
        if (record.get("prayer"), record.get("day")) in recorded:
            continue
        fired_at = record.get("fired_at")
        try:
            moment = datetime.fromisoformat(str(fired_at))
        except (TypeError, ValueError):
            continue
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        if now - moment <= ANSWER_WINDOW:
            waiting.append((moment, record))
    return max(waiting, key=lambda pair: pair[0])[1] if waiting else None


def record_prayer_answer(event: Any, source: Any, now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """Record the prayer a short "yes" is answering; returns the entry, or None when nothing applies."""
    now = now or datetime.now(UTC)
    text = str(getattr(event, "text", "") or "")
    answer = classify(text)
    if answer is None:
        return None
    scope = UserScope(identity_for(source))
    if not scope.allows("utility"):
        return None
    # The path, not guard(): a message from someone with no reminders must not create their space.
    store = store_mod.ReminderStore(scope.root / "utility" / store_mod.FILE_NAME)
    if not store.exists():
        return None
    entry: Optional[dict[str, Any]] = None
    with store.edit() as data:
        question = _awaiting_answer(data, now)
        if question is None:
            return None
        if answer == "yes":
            entry = {"prayer": question.get("prayer"), "day": question.get("day"),
                     "at": now.isoformat(), "recorded_at": now.isoformat(), "source": "reply"}
            data.setdefault("prayer_log", []).append(entry)
        question["skipped"] = "answered in the chat"
        question["answered"] = answer
        question["answered_at"] = now.isoformat()
    if entry is not None:
        logger.info("reminders: recorded %s for %s from a reply", entry.get("prayer"), entry.get("day"))
    return entry
