"""``brief``: the morning brief, its sources, its hour, and what he wants more or less of.

The brief is one capability over many declared sources: what he asked for today is whatever the
sources he has on found, filtered down to what is worth his attention, sent at a moment he chose.
Two things are his alone and are never guessed: the time (asked once, then stored per person) and
what he cares about (learned from what he replies to, and from what he says out loud).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Optional

from briefing import interest, schedule as schedule_mod
from briefing import store as store_mod
from briefing.engine import build, checked, effective, feeds_for
from briefing.render import render_brief
from briefing.sources import declared
from gateway.session_context import get_session_env
from gateway.user_scope import ScopeRefusal, scope_from_env
from hermes_time import get_timezone_name
from tools.registry import registry, tool_error

ACTIONS = ("now", "sources", "schedule", "stop", "status", "feedback")

QUESTION = {
    "ar": (
        "أبعتهولك إمتى كل يوم؟ اختار: وقت ثابت تقوله (مثلاً ٨ الصبح)، ولا نافذة الصبح "
        "أبعت جواها في وقت مختلف كل يوم (مثلاً بين ٩ و١٢)."
    ),
    "en": (
        "When should it reach you every day? Either a fixed hour you name (say 8 am), or a morning "
        "window I send inside at a different moment each day (say 9 to 12)."
    ),
}
SIGNALS = {
    "ar": "مفيش إشعار قراءة ولا تتبع لينك في المحادثة؛ اللي بيتعلم منه هو ردك وطلبك.",
    "en": "No read receipts and no link tracking in chat; what it learns from is your reply and your ask.",
}


def _scope():
    return scope_from_env()


def _route() -> dict[str, Any]:
    platform = get_session_env("HERMES_SESSION_PLATFORM", "")
    chat_id = get_session_env("HERMES_SESSION_CHAT_ID", "")
    thread_id = get_session_env("HERMES_SESSION_THREAD_ID", "")
    return {"platform": platform or "", "chat_id": str(chat_id or ""), "thread_id": str(thread_id or "") or None}


def _session_id() -> str:
    return str(get_session_env("HERMES_SESSION_ID", "") or "")


def _default_zone() -> str:
    return get_timezone_name() or "UTC"


def _identity(scope) -> dict[str, Any]:
    return {
        "platform": scope.identity.platform,
        "user_id": scope.identity.user_id,
        "role": scope.identity.role,
        "key": scope.identity.key,
    }


def _language(explicit: str, stored: str = "") -> str:
    for value in (explicit, stored):
        text = str(value or "").strip().lower()
        if text.startswith("en"):
            return "en"
        if text.startswith("ar"):
            return "ar"
    return "ar"


def _store():
    try:
        return store_mod.BriefStore.for_scope(_scope()), None
    except ScopeRefusal as err:  # a blocked speaker hears the same words as any miss
        return None, tool_error(str(err), success=False)


def _chosen_sources(asked: Any) -> list[str]:
    """The sources he asked for, kept to the ones that are actually declared."""
    known = [spec.name for spec in declared()]
    wanted = [str(name).strip() for name in (asked or []) if str(name).strip()]
    chosen = [name for name in wanted if name in known]
    return chosen or ["free_games"]


def _now(args: dict[str, Any]) -> str:
    """Today's brief, built but not sent: the same filter and the same sources the morning uses."""
    store, refusal = _store()
    if refusal is not None:
        return refusal
    data = store.load()
    current, _ = effective(data, store_mod.legacy(store))
    zone_name = str(args.get("timezone") or (current or {}).get("timezone") or _default_zone())
    language = _language(str(args.get("language") or ""), str((current or {}).get("language") or ""))
    names = _chosen_sources(args.get("sources") or (current or {}).get("sources"))
    moment = datetime.now(UTC)
    feeds = feeds_for(names)
    selection = build({**data, "schedule": {**(current or {}), "timezone": zone_name}}, now=moment, feeds=feeds)
    text = render_brief(selection, language=language, zone_name=zone_name, now=moment, checked=checked(feeds))
    return json.dumps(
        {
            "success": True,
            "sent": False,
            "text": text,
            "quiet": selection.quiet,
            "sources": [
                {"name": name, "ok": feed.ok, "count": len(feed.items), "error": feed.error}
                for name, feed in feeds.items()
            ],
            "items": [
                {"source": item.source, "title": item.title, "url": item.url, "score": selection.scores.get(item.key)}
                for item in selection.items
            ],
            "considered": selection.considered,
            "dropped": selection.dropped,
            "judged": selection.judged,
        },
        ensure_ascii=False,
    )


def _sources(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    data = store.load()
    current, origin = effective(data, store_mod.legacy(store))
    on = _chosen_sources((current or {}).get("sources"))
    return json.dumps(
        {
            "success": True,
            "scheduled": bool(current and current.get("enabled")),
            "origin": origin,
            "sources": [
                {
                    "name": spec.name,
                    "label": spec.label_for("ar"),
                    "on": spec.name in on,
                    "judged": spec.judge,
                }
                for spec in declared()
            ],
        },
        ensure_ascii=False,
    )


def _schedule(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    route = _route()
    if not route["chat_id"]:
        return tool_error("البريف محتاج محادثة أوصله فيها (واتساب/تليجرام/الديسكتوب).", success=False)
    scope = _scope()
    data = store.load()
    language = _language(str(args.get("language") or ""), str((data.get("schedule") or {}).get("language") or ""))
    zone_name = str(args.get("timezone") or "").strip() or _default_zone()
    mode = str(args.get("mode") or "").strip().lower()
    at = schedule_mod.parse_time(str(args.get("time") or ""))
    start = schedule_mod.parse_time(str(args.get("window_start") or ""))
    end = schedule_mod.parse_time(str(args.get("window_end") or ""))
    if mode not in (schedule_mod.FIXED, schedule_mod.WINDOW):
        mode = schedule_mod.WINDOW if (start or end) else (schedule_mod.FIXED if at else "")
    if not mode or (mode == schedule_mod.FIXED and at is None):
        # No time and no window: ask him. Choosing an hour for him is the one thing he ruled out.
        return json.dumps(
            {"success": True, "scheduled": False, "needs_time": True, "question": QUESTION[language]},
            ensure_ascii=False,
        )
    sources = _chosen_sources(args.get("sources"))
    current = schedule_mod.make(
        mode=mode,
        timezone=zone_name,
        language=language,
        route=route,
        time=at,
        window=(start or schedule_mod.MORNING[0], end or schedule_mod.MORNING[1]),
        sources=sources,
        session_id=_session_id(),
    )
    with store.edit() as edited:
        edited["schedule"] = current
        edited["identity"] = _identity(scope)
        edited["sources"] = sources
    return json.dumps(
        {
            "success": True,
            "scheduled": True,
            "mode": current["mode"],
            "time": current.get("time"),
            "window": [current.get("window_start"), current.get("window_end")] if current["mode"] == schedule_mod.WINDOW else None,
            "timezone": zone_name,
            "sources": sources,
            "note": schedule_mod.describe(current, language),
        },
        ensure_ascii=False,
    )


def _stop(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    with store.edit() as data:
        current = data.get("schedule")
        if isinstance(current, dict):
            current["enabled"] = False
            data["schedule"] = current
        else:
            data["schedule"] = {"enabled": False}
    return json.dumps({"success": True, "enabled": False}, ensure_ascii=False)


def _status(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    data = store.load()
    current, origin = effective(data, store_mod.legacy(store))
    language = _language(str(args.get("language") or ""), str((current or {}).get("language") or ""))
    zone_name = str((current or {}).get("timezone") or _default_zone())
    moment = datetime.now(UTC)
    local = moment.astimezone(schedule_mod.zone(zone_name))
    today = schedule_mod.target(current, store.identity_key, local.date()) if current else None
    tomorrow = schedule_mod.target(current, store.identity_key, local.date() + timedelta(days=1)) if current else None
    return json.dumps(
        {
            "success": True,
            "enabled": bool(current and current.get("enabled")),
            "origin": origin,
            "mode": (current or {}).get("mode"),
            "time": (current or {}).get("time"),
            "window": [(current or {}).get("window_start"), (current or {}).get("window_end")] if current else None,
            "timezone": zone_name,
            "language": (current or {}).get("language"),
            "sources": (current or {}).get("sources") or [],
            "last_sent_day": (current or {}).get("last_sent_day"),
            "last_error": (current or {}).get("last_error"),
            "today": today,
            "tomorrow": tomorrow,
            "learned": interest.describe(dict(data.get("interest") or {})),
            "signals": SIGNALS[language],
            "note": schedule_mod.describe(current, language),
        },
        ensure_ascii=False,
    )


def _feedback(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    term = str(args.get("term") or "").strip()
    polarity = str(args.get("polarity") or "more").strip().lower()
    if not term:
        return tool_error("قولي الكلمة أو الحاجة اللي عايز أكتر منها أو أقل.", success=False)
    with store.edit() as data:
        weights = interest.remember(dict(data.get("interest") or {}), term, polarity)
        data["interest"] = weights
    return json.dumps(
        {"success": True, "term": term, "polarity": "less" if polarity == "less" else "more"},
        ensure_ascii=False,
    )


_HANDLERS = {
    "now": _now,
    "sources": _sources,
    "schedule": _schedule,
    "stop": _stop,
    "status": _status,
    "feedback": _feedback,
}


def brief_tool(action: str = "now", **args: Any) -> str:
    """Dispatch one brief action; every handler returns a JSON string."""
    name = str(action or "now").strip().lower()
    handler = _HANDLERS.get(name)
    if handler is None:
        return tool_error(f"Unknown action '{action}'. One of: {', '.join(ACTIONS)}.", success=False)
    return handler(args)


BRIEF_SCHEMA: dict[str, Any] = {
    "name": "brief",
    "description": """The daily brief: whatever his sources found today, filtered to what is worth his attention, sent at his own moment.

'sources' lists the declared sources (free games first) and which are on. 'now' builds today's
brief without sending it - the same text the morning sends. 'schedule' turns the daily brief on: it
needs HIS time - either mode 'fixed' with a time he named, or mode 'window' with a morning window
where the moment changes every day. If he says "every day" without a time, call it with no time and
ask him; never pick an hour for him. 'stop' turns it off, 'status' shows what is set and when the
next one goes out, 'feedback' records a term he wants more or less of ('more'/'less').

The brief never pads: a morning with nothing worth sending says so in one line. It learns only from
what he actually writes back and asks for - there are no read receipts or click tracking in chat.""",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "time": {"type": "string", "description": "schedule: the hour he chose, e.g. '07:00' or '7 am'."},
            "mode": {"type": "string", "enum": ["fixed", "window"], "description": "schedule: a fixed hour, or a window the moment moves inside."},
            "window_start": {"type": "string", "description": "schedule/window: earliest moment, e.g. '07:00'."},
            "window_end": {"type": "string", "description": "schedule/window: latest moment, e.g. '10:30'."},
            "timezone": {"type": "string", "description": "IANA zone for the times, e.g. Africa/Cairo."},
            "language": {"type": "string", "description": "'ar' or 'en' for the brief's wording."},
            "sources": {"type": "array", "items": {"type": "string"}, "description": "sources to include; default free_games."},
            "term": {"type": "string", "description": "feedback: the word or thing he wants more or less of."},
            "polarity": {"type": "string", "enum": ["more", "less"], "description": "feedback: which way."},
        },
        "required": ["action"],
    },
}

registry.register(
    name="brief",
    toolset="brief",
    schema=BRIEF_SCHEMA,
    handler=lambda args, **kw: brief_tool(**args),
    description="A daily brief from declared sources, filtered to what matters, at his own time.",
    emoji="☀️",
)
