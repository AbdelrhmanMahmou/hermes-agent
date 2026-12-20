"""One morning's brief for each person whose own moment has come.

The gateway's housekeeping tick calls :func:`tick` once a minute. Each identity's own file decides
whether its moment has come, so a tick that finds nobody due costs one file read per person and no
network at all. When somebody is due, every source they have on is read once - shared across
everyone due at the same moment - then filtered, rendered and delivered into the chat that asked
for it. What he wrote back after the last brief is settled here too, before today's is built.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

from briefing import interest, transcript
from briefing.filter import Selection, select
from briefing.model import Item, SourceFeed, zone
from briefing.render import render_brief
from briefing.schedule import due
from briefing.sources import get as source_for
from briefing import store as store_mod

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
LEARN_AFTER = timedelta(hours=2)


def feeds_for(names, *, fetch_fn: Optional[Callable] = None) -> dict[str, SourceFeed]:
    """Ask every source this person has on, once each; a failing source is named, never fatal."""
    feeds: dict[str, SourceFeed] = {}
    for name in names:
        spec = source_for(name)
        if spec is None:
            continue
        try:
            feeds[name] = (fetch_fn or (lambda chosen: chosen.fetch()))(spec)
        except Exception as err:  # one source's bug must not cost the rest of the brief
            logger.warning("brief: source %s failed", name, exc_info=True)
            feeds[name] = SourceFeed(items=(), error=f"{type(err).__name__}: {err}")
    return feeds


def checked(feeds: dict[str, SourceFeed]) -> tuple[tuple[str, int, str], ...]:
    """What was read this morning, so the brief can say what it looked at and what did not answer."""
    return tuple((name, len(feed.items), "" if feed.ok else str(feed.error or "")) for name, feed in feeds.items())


def build(
    data: dict[str, Any],
    *,
    now: datetime,
    feeds: dict[str, SourceFeed],
    judge_fn: Optional[Callable] = None,
) -> Selection:
    """Today's brief for one person: their own history and learned interest decide what survives."""
    zone_name = str((data.get("schedule") or {}).get("timezone") or "UTC")
    local = now.astimezone(zone(zone_name))
    history = data.get("history") if isinstance(data.get("history"), dict) else {}
    return select(
        feeds,
        dict(data.get("interest") or {}),
        today=local.date(),
        history=history,
        judge_fn=judge_fn,
    )


def effective(data: dict[str, Any], legacy: Optional[dict[str, Any]]) -> tuple[Optional[dict[str, Any]], str]:
    """The schedule in force: the brief's own when it has one, else the free-games setting it inherited."""
    current = data.get("schedule")
    if isinstance(current, dict):
        return current, "brief"
    if isinstance(legacy, dict):
        return legacy, "legacy"
    return None, "none"


def _log_items(entry: dict[str, Any]) -> tuple[Item, ...]:
    return tuple(
        Item(source=str(row.get("source") or ""), key=str(row.get("key") or ""),
             title=str(row.get("title") or ""), tags=tuple(row.get("tags") or []))
        for row in entry.get("items") or []
        if isinstance(row, dict) and row.get("key")
    )


def learn(
    data: dict[str, Any],
    *,
    now: datetime,
    reader: Optional[Callable] = None,
) -> bool:
    """Settle each delivered brief with what he wrote back; ``True`` when the weights moved."""
    weights = interest.decay(dict(data.get("interest") or {}))
    history = data.get("history") if isinstance(data.get("history"), dict) else {}
    changed = False
    for entry in data.get("log") or []:
        if not isinstance(entry, dict) or entry.get("learned"):
            continue
        try:
            sent_at = datetime.fromisoformat(str(entry.get("at") or ""))
        except ValueError:
            entry["learned"] = True
            continue
        if now - sent_at < LEARN_AFTER:
            continue
        replies = (reader or transcript.replies_after)(str(entry.get("session_id") or ""), sent_at)
        entry["learned"] = True
        changed = True
        if not replies:
            entry["signal"] = "no reply: nothing learned"
            continue
        weights, passed = interest.settle(weights, _log_items(entry), replies)
        entry["signal"] = f"{len(replies)} replies"
        for key in passed:
            record = history.setdefault(key, {"sent": 0, "passed": 0})
            record["passed"] = int(record.get("passed") or 0) + 1
    data["interest"] = weights
    data["history"] = history
    return changed


def _deliver(route: dict[str, Any], text: str) -> tuple[bool, Optional[str]]:
    from reminders.delivery import deliver

    return deliver(route, text)


def _deliver_one(
    store: store_mod.BriefStore,
    data: dict[str, Any],
    current: dict[str, Any],
    origin: str,
    *,
    now: datetime,
    feeds: dict[str, SourceFeed],
    judge_fn: Optional[Callable],
    deliver_fn: Optional[Callable],
) -> dict[str, Any]:
    """Build, send, and record one person's brief; the caller holds the store's lock."""
    zone_name = str(current.get("timezone") or "UTC")
    language = str(current.get("language") or "ar")
    selection = build(data, now=now, feeds=feeds, judge_fn=judge_fn)
    text = render_brief(selection, language=language, zone_name=zone_name, now=now, checked=checked(feeds))
    delivered, error = (deliver_fn or _deliver)(dict(current.get("route") or {}), text)
    local = now.astimezone(zone(zone_name))
    attempts = int(current.get("attempts") or 0) + 1
    current["attempts"] = attempts
    current["last_error"] = error
    if delivered or attempts >= MAX_ATTEMPTS:
        current["last_sent_day"] = local.date().isoformat()
        current["last_sent_at"] = now.isoformat()
        current["attempts"] = 0
        store_mod.remember(data, selection.items, now, str(current.get("session_id") or ""))
    if origin == "brief":
        data["schedule"] = current
    elif current.get("last_sent_day"):
        store_mod.stamp_legacy(store, str(current["last_sent_day"]), now)
    return {"path": str(store.path), "delivered": delivered, "error": error, "text": text}


def tick(
    root: Optional[Path] = None,
    *,
    now: Optional[datetime] = None,
    deliver_fn: Optional[Callable] = None,
    fetch_fn: Optional[Callable] = None,
    reader: Optional[Callable] = None,
    judge_fn: Optional[Callable] = None,
) -> list[dict[str, Any]]:
    """Send every person whose brief is due; one read of the sources serves everyone due today."""
    moment = now or datetime.now(UTC)
    outcomes: list[dict[str, Any]] = []
    cache: dict[tuple[str, ...], dict[str, SourceFeed]] = {}
    for store in store_mod.stores(root):
        with store_mod.locked(store.path):
            data = store.load()
            current, origin = effective(data, store_mod.legacy(store))
            learned = learn(data, now=moment, reader=reader)
            key = str((data.get("identity") or {}).get("key") or store.identity_key)
            if not current or not due(current, key, moment):
                if learned:
                    store.save(data)
                continue
            names = tuple(current.get("sources") or ["free_games"])
            if names not in cache:
                cache[names] = feeds_for(names, fetch_fn=fetch_fn)
            outcomes.append(
                _deliver_one(
                    store, data, current, origin,
                    now=moment, feeds=cache[names], judge_fn=judge_fn, deliver_fn=deliver_fn,
                )
            )
            store.save(data)
    return outcomes


def tick_safely() -> list[dict[str, Any]]:
    """The gateway chore's entry point: never let one person's file stop the others."""
    try:
        return tick()
    except Exception:
        logger.warning("brief tick failed", exc_info=True)
        return []
