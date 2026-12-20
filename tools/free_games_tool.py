"""``free_games``: what is free to keep right now, and the morning list he asked for.

The list is deterministic - store feeds and pages, no model call - and every entry carries the
store's own claim page and the last day of the offer. Each entry also says what kind of free it is,
because "free" covers a giveaway he keeps, a free weekend and a trial, and he asked for the first.

The morning list is his own setting in his own space. If he asks for it without a time, this asks
him what time instead of choosing one for him - the one behaviour he called out by name.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any, Optional

from freegames.aggregate import collect
from freegames.daily import DailyStore, parse_time
from freegames.render import render_report
from gateway.session_context import get_session_env
from gateway.user_scope import ScopeRefusal, scope_from_env
from hermes_time import get_timezone_name
from tools.registry import registry, tool_error

ACTIONS = ("list", "remind", "stop", "status")

QUESTION = {
    "ar": "أبعتهولك الساعة كام كل يوم؟ قولي الوقت وأنا أظبطه.",
    "en": "What time should I send it every day? Tell me the time and I will set it.",
}


def _scope():
    return scope_from_env()


def _route() -> dict[str, Any]:
    """The chat this turn came from: where the morning list goes back to."""
    platform = get_session_env("HERMES_SESSION_PLATFORM", "")
    chat_id = get_session_env("HERMES_SESSION_CHAT_ID", "")
    thread_id = get_session_env("HERMES_SESSION_THREAD_ID", "")
    return {"platform": platform or "", "chat_id": str(chat_id or ""), "thread_id": str(thread_id or "") or None}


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
    """Arabic unless the caller asked for English: the person this is built for reads Arabic."""
    for value in (explicit, stored):
        text = str(value or "").strip().lower()
        if text.startswith("en"):
            return "en"
        if text.startswith("ar"):
            return "ar"
    return "ar"


def _store():
    """This speaker's settings, or the refusal JSON to return instead."""
    try:
        return DailyStore.for_scope(_scope()), None
    except ScopeRefusal as err:  # a blocked speaker hears the same words as any miss
        return None, tool_error(str(err), success=False)


def _offer(offer) -> dict[str, Any]:
    return {
        "store": offer.store,
        "title": offer.title,
        "kind": offer.kind,
        "reason": offer.reason,
        "claim_url": offer.claim_url,
        "direct_link": offer.direct,
        "ends_at": offer.ends_at,
        "ends_date": offer.ends_date,
        "ends_known": offer.ends_known,
        "worth": offer.worth,
    }


def _list(args: dict[str, Any]) -> str:
    zone = str(args.get("timezone") or "").strip() or _default_zone()
    language = _language(str(args.get("language") or ""))
    report = collect()
    text = render_report(report, language=language, zone=zone)
    payload = {
        "success": True,
        "text": text,
        "timezone": zone,
        "keep": [_offer(offer) for offer in report.keep],
        "unclear": [_offer(offer) for offer in report.unclear],
        "excluded": [_offer(offer) for offer in report.excluded],
        "discounts": [
            {"store": row.store, "title": row.title, "percent": row.percent, "url": row.url, "price": row.price}
            for row in report.discounts
        ],
        "sources": [
            {"name": result.name, "ok": result.ok, "count": result.count, "error": result.error}
            for result in report.sources
        ],
        "missing_sources": [result.name for result in report.missing],
        "silent_stores": list(report.silent_stores()),
    }
    return json.dumps(payload, ensure_ascii=False)


def _remind(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    route = _route()
    if not route["chat_id"]:
        return tool_error("اللستة اليومية محتاجة محادثة أوصل فيها (واتساب/تليجرام/الديسكتوب).", success=False)
    scope = _scope()
    asked = str(args.get("time") or "").strip()
    at = parse_time(asked)
    language = _language(str(args.get("language") or ""))
    if at is None:
        # No time, or one that does not read as a time: ask him. Choosing an hour for him is the one
        # thing he asked never to do, so nothing is stored until he answers.
        return json.dumps(
            {
                "success": True,
                "scheduled": False,
                "needs_time": True,
                "question": QUESTION[language],
                "asked": asked,
            },
            ensure_ascii=False,
        )
    zone = str(args.get("timezone") or "").strip() or _default_zone()
    with store.edit() as data:
        daily = data.get("daily") or {}
        daily.update(
            {
                "enabled": True,
                "time": at,
                "timezone": zone,
                "language": language,
                "route": route,
                "attempts": 0,
            }
        )
        data["daily"] = daily
        data["identity"] = _identity(scope)
    note = f"أبعتهالك كل يوم الساعة {at} بتوقيت {zone}." if language == "ar" else (
        f"I will send it every day at {at} ({zone})."
    )
    return json.dumps(
        {"success": True, "scheduled": True, "time": at, "timezone": zone, "note": note},
        ensure_ascii=False,
    )


def _stop(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    with store.edit() as data:
        daily = data.get("daily") or {}
        daily["enabled"] = False
        data["daily"] = daily
    return json.dumps({"success": True, "enabled": False}, ensure_ascii=False)


def _status(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    daily = store.load().get("daily") or {}
    return json.dumps(
        {
            "success": True,
            "enabled": bool(daily.get("enabled")),
            "time": daily.get("time"),
            "timezone": daily.get("timezone") or _default_zone(),
            "language": daily.get("language"),
            "last_sent_day": daily.get("last_sent_day"),
            "last_error": daily.get("last_error"),
        },
        ensure_ascii=False,
    )


_HANDLERS = {"list": _list, "remind": _remind, "stop": _stop, "status": _status}


def free_games_tool(action: str = "list", **args: Any) -> str:
    """Dispatch one free-games action; every handler returns a JSON string."""
    name = str(action or "list").strip().lower()
    handler = _HANDLERS.get(name)
    if handler is None:
        return tool_error(f"Unknown action '{action}'. One of: {', '.join(ACTIONS)}.", success=False)
    return handler(args)


FREE_GAMES_SCHEMA: dict[str, Any] = {
    "name": "free_games",
    "description": """Games that are free to keep right now, and the daily list.

'list' returns what is free today across Epic, Steam, GOG, itch.io, Prime Gaming and the other
stores that run giveaways. Every entry carries the store's own claim page and the last day of the
offer, and says which kind of free it is: yours to keep, a free weekend, a trial, or not stated -
only the first is what he wants. A store that did not answer is named instead of being dropped, and
an offer whose end date the source did not state says so. Deep discounts come after the giveaways.

'remind' sets a daily delivery into this chat, and only with a time he gave: if he says "every day"
or "remind me about it" without a time, call 'remind' without 'time' and ask him what time - never
pick one for him. 'stop' turns it off, 'status' shows what is set. The setting is this person's own
and is never shown to anyone else.""",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "time": {"type": "string", "description": "remind: the hour he chose, e.g. '07:00' or '7 am'."},
            "timezone": {"type": "string", "description": "IANA zone for the times, e.g. Africa/Cairo."},
            "language": {"type": "string", "description": "'ar' or 'en' for the digest's wording."},
        },
        "required": ["action"],
    },
}

registry.register(
    name="free_games",
    toolset="free_games",
    schema=FREE_GAMES_SCHEMA,
    handler=lambda args, **kw: free_games_tool(**args),
    description="Free games that stay in the library, with claim links and end dates.",
    emoji="🎮",
)
