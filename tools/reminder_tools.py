"""``reminder``: a timer, or prayer-time nudges, in the speaker's own space.

Every record is written into the speaker's own ``utility`` store, keyed by the identity the runtime
exported for this turn (``gateway/user_scope.py``) - never by anything a message body can name - so
one person's reminders are listed, cancelled and fired only for them. The chat a reminder goes back
to is the chat it was set from, captured here and never taken from an argument.

The gateway's reminder tick (``reminders.engine``) does the firing, so a reminder survives a
restart, fires in the speaker's own local time, and says it is late when it fires after the fact.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any, Optional

from gateway.session_context import get_session_env
from gateway.user_scope import ScopeRefusal, scope_from_env
from hermes_time import get_timezone_name
from reminders import prayer as prayer_plan
from reminders import store as store_mod
from reminders.parse import WhenError, parse_when, zone_for
from tools.registry import registry, tool_error

logger = logging.getLogger(__name__)

_ARABIC = re.compile(r"[\u0600-\u06ff]")

ACTIONS = ("set", "list", "cancel", "prayer_set", "prayer_off", "prayed", "status")


def _now() -> datetime:
    return datetime.now(UTC)


def _default_zone() -> str:
    """The profile's zone, or UTC when it cannot be read: a reminder is never silently shifted."""
    try:
        name = get_timezone_name()
    except Exception:  # no timezone module, or none configured: UTC is the honest default
        logger.warning("reminders: no timezone could be read, using UTC", exc_info=True)
        return "UTC"
    return name or "UTC"


def _scope():
    return scope_from_env()


def _route() -> dict[str, Any]:
    """The chat this turn came from: where its reminders go back to."""
    try:
        platform = get_session_env("HERMES_SESSION_PLATFORM", "")
        chat_id = get_session_env("HERMES_SESSION_CHAT_ID", "")
        thread_id = get_session_env("HERMES_SESSION_THREAD_ID", "")
    except Exception:  # no session context (a cron tick, a test): nothing to route back to
        logger.warning("reminders: no session context; the reminder has no chat to return to",
                       exc_info=True)
        platform = chat_id = thread_id = ""
    return {"platform": platform or "", "chat_id": str(chat_id or ""),
            "thread_id": str(thread_id or "") or None}


def _identity(scope) -> dict[str, Any]:
    return {"platform": scope.identity.platform, "user_id": scope.identity.user_id,
            "role": scope.identity.role, "key": scope.identity.key}


def _language(explicit: str, text: str) -> str:
    if str(explicit or "").lower().startswith("en"):
        return "en"
    if str(explicit or "").lower().startswith("ar"):
        return "ar"
    return "ar" if _ARABIC.search(text or "") else "en"


def _store():
    """This speaker's store, or the refusal JSON to return instead."""
    try:
        return store_mod.ReminderStore.for_scope(_scope()), None
    except ScopeRefusal as err:  # a blocked speaker: the same words as any miss
        return None, tool_error(str(err), success=False)


def _iso(value: Any) -> str:
    return str(value or "")


def _public(record: dict[str, Any]) -> dict[str, Any]:
    """One reminder as the speaker reads it back."""
    return {"id": record.get("id"), "kind": record.get("kind"), "text": record.get("text"),
            "due_at": record.get("due_at"), "local_due": record.get("local_due"),
            "timezone": record.get("timezone"), "status": record.get("status"),
            "late": bool(record.get("late")), "fired_at": record.get("fired_at")}


def _set(args: dict[str, Any]) -> str:
    text = str(args.get("text") or "").strip()
    when = str(args.get("when") or "").strip()
    if not text:
        return tool_error("محتاج تقولي أفكرك بإيه.", success=False)
    if not when:
        return tool_error("محتاج وقت: زي 'in 30m' أو '21:30' أو 'tomorrow 08:00'.", success=False)
    store, refusal = _store()
    if refusal is not None:
        return refusal
    route = _route()
    if not route["chat_id"]:
        return tool_error("التذكير محتاج محادثة أوصل فيها (واتساب/تليجرام/الديسكتوب).", success=False)
    scope = _scope()
    data = store.load()
    asked_zone = str(args.get("timezone") or "").strip()
    zone_name = asked_zone or data.get("timezone") or _default_zone()
    inherited = not asked_zone and not data.get("timezone") and scope.identity.role != "owner"
    now = _now()
    try:
        due = parse_when(when, zone_for(zone_name), now)
    except WhenError as err:
        return tool_error(str(err), success=False)
    if due.at <= now - timedelta(seconds=60):
        return tool_error("الوقت ده عدّى. ابعت وقت جاي.", success=False)
    record = {
        "id": store_mod.new_id(), "kind": "timer", "text": text,
        "language": _language(args.get("language") or "", text),
        "due_at": due.utc_iso, "local_due": due.local_iso, "timezone": due.zone,
        "status": store_mod.PENDING, "created_at": now.isoformat(), "attempts": 0,
        "route": route, "identity": _identity(scope),
    }
    data["identity"] = _identity(scope)
    data["timezone"] = due.zone
    data.setdefault("reminders", []).append(record)
    store.save(data)
    note = due.note
    if inherited:
        note = (note + " " if note else "") + (
            f"اتحسب على توقيت {due.zone}؛ لو انت في مكان تاني ابعت التوقيت وأنا أعدله.")
    return json.dumps({"success": True, "reminder_id": record["id"], "due_at": record["due_at"],
                       "local_due": record["local_due"], "timezone": record["timezone"],
                       "note": note}, ensure_ascii=False)


def _list(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    data = store.load()
    pending = sorted(store_mod.pending(data), key=lambda record: _iso(record.get("due_at")))
    done = [record for record in data.get("reminders") or []
            if record.get("status") in (store_mod.FIRED, store_mod.CANCELLED, store_mod.FAILED)]
    done = sorted(done, key=lambda record: _iso(record.get("fired_at") or record.get("due_at")))[-5:]
    payload = {"success": True, "timezone": data.get("timezone"),
               "pending": [_public(record) for record in pending],
               "recent": [_public(record) for record in done] if args.get("include_done") else []}
    plan = data.get("prayer") or {}
    if plan:
        payload["prayer"] = {key: plan.get(key) for key in
                             ("enabled", "city", "timezone", "method", "lead_minutes", "follow_up_minutes", "language")}
    return json.dumps(payload, ensure_ascii=False)


def _cancel(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    reminder_id = str(args.get("reminder_id") or "").strip()
    if not reminder_id:
        return tool_error("محتاج رقم التذكير (شوفه في القائمة).", success=False)
    with store.edit() as data:
        cancelled = store_mod.cancel(data, reminder_id)
    if not cancelled:
        return tool_error("مفيش تذكير بالرقم ده.", success=False)
    return json.dumps({"success": True, "cancelled": reminder_id}, ensure_ascii=False)


def _prayer_set(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    route = _route()
    if not route["chat_id"]:
        return tool_error("تذكير الصلاة محتاج محادثة أوصل فيها.", success=False)
    scope = _scope()
    try:
        plan = prayer_plan.plan_from(
            city=str(args.get("city") or "").strip(),
            method=str(args.get("method") or "").strip(),
            timezone=str(args.get("timezone") or "").strip(),
            lead_minutes=args.get("lead_minutes"),
            follow_up_minutes=args.get("follow_up_minutes"),
            language=str(args.get("language") or "").strip(),
            latitude=args.get("latitude"),
            longitude=args.get("longitude"),
            route=route,
        )
    except (ValueError, WhenError) as err:
        return tool_error(str(err), success=False)
    now = _now()
    with store.edit() as data:
        for record in store_mod.pending(data):
            if record.get("kind") == "prayer":
                record["status"] = store_mod.CANCELLED
        data["identity"] = _identity(scope)
        data["timezone"] = plan["timezone"]
        data["prayer"] = plan
        armed = prayer_plan.ensure_next(data, now)
    upcoming = prayer_plan.next_slot(plan, now)
    return json.dumps({
        "success": True,
        "prayer": {key: plan.get(key) for key in
                   ("enabled", "city", "timezone", "method", "lead_minutes", "follow_up_minutes", "language")},
        "next": ({"prayer": upcoming["prayer"], "adhan": upcoming["adhan"].isoformat()} if upcoming else None),
        "armed": [{"id": record["id"], "phase": record["phase"], "due_at": record["due_at"]} for record in armed],
    }, ensure_ascii=False)


def _prayer_off(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    with store.edit() as data:
        plan = data.get("prayer") or {}
        plan["enabled"] = False
        data["prayer"] = plan
        for record in store_mod.pending(data):
            if record.get("kind") == "prayer":
                record["status"] = store_mod.CANCELLED
    return json.dumps({"success": True, "prayer": {"enabled": False}}, ensure_ascii=False)


def _prayed(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    now = _now()
    with store.edit() as data:
        plan = data.get("prayer") or {}
        zone_name = str(args.get("timezone") or "").strip() or plan.get("timezone") or data.get("timezone") or _default_zone()
        try:
            zone = zone_for(zone_name)
        except WhenError as err:
            return tool_error(str(err), success=False)
        local = now.astimezone(zone)
        name = str(args.get("prayer") or "").strip().lower()
        if not name:
            name = _last_prayer(plan, local) or ""
        if name not in prayer_plan.PRAYERS:
            return tool_error("قولي أي صلاة: fajr / dhuhr / asr / maghrib / isha.", success=False)
        day = local.date().isoformat()
        existing = [saved for saved in data.get("prayer_log") or []
                    if saved.get("prayer") == name and saved.get("day") == day]
        entry = existing[0] if existing else {"prayer": name, "day": day, "at": local.isoformat(),
                                             "recorded_at": now.isoformat()}
        if not existing:
            data.setdefault("prayer_log", []).append(entry)
        for record in store_mod.pending(data):
            if (record.get("kind") == "prayer" and record.get("phase") == "followup"
                    and record.get("prayer") == name and record.get("day") == entry["day"]):
                record["status"] = store_mod.FIRED
                record["fired_at"] = now.isoformat()
                record["skipped"] = "already recorded"
        total = sum(1 for saved in data["prayer_log"]
                    if saved.get("day") == entry["day"] and saved.get("prayer") == name)
    return json.dumps({"success": True, "recorded": entry, "already_recorded": bool(existing),
                       "times_this_prayer_today": total}, ensure_ascii=False)


def _last_prayer(plan: dict[str, Any], local: datetime) -> Optional[str]:
    """The most recent prayer whose adhan has passed today, for a bare "I prayed"."""
    if not plan.get("latitude"):
        return None
    try:
        table = prayer_plan.times_for(plan, date(local.year, local.month, local.day))
    except Exception:  # a plan that cannot produce times names no prayer; the caller asks
        logger.warning("reminders: no prayer table for the plan", exc_info=True)
        return None
    latest = None
    for name in prayer_plan.PRAYERS:
        stamp = table.get(name)
        if not stamp:
            continue
        hour, minute = (int(part) for part in stamp.split(":"))
        if (hour, minute) <= (local.hour, local.minute):
            latest = name
    return latest


def _status(args: dict[str, Any]) -> str:
    store, refusal = _store()
    if refusal is not None:
        return refusal
    data = store.load()
    plan = data.get("prayer") or {}
    return json.dumps({
        "success": True,
        "timezone": data.get("timezone") or _default_zone(),
        "pending": len(store_mod.pending(data)),
        "prayer": ({key: plan.get(key) for key in
                    ("enabled", "city", "timezone", "method", "lead_minutes", "follow_up_minutes")} if plan else None),
        "prayed_today": sorted({entry.get("prayer") for entry in data.get("prayer_log") or []
                                if entry.get("day") == _now().astimezone(zone_for(data.get("timezone") or _default_zone())).date().isoformat()}),
    }, ensure_ascii=False)


_HANDLERS = {"set": _set, "list": _list, "cancel": _cancel, "prayer_set": _prayer_set,
             "prayer_off": _prayer_off, "prayed": _prayed, "status": _status}


def reminder_tool(action: str = "", **args: Any) -> str:
    """Dispatch one reminder action; every handler returns a JSON string."""
    name = str(action or "").strip().lower()
    handler = _HANDLERS.get(name)
    if handler is None:
        return tool_error(f"Unknown action '{action}'. One of: {', '.join(ACTIONS)}.", success=False)
    return handler(args)


REMINDER_SCHEMA: dict[str, Any] = {
    "name": "reminder",
    "description": """Reminders and prayer nudges for the person in this conversation.

'set' with 'when' ("in 30m", "21:30", "tomorrow 08:00", or an ISO timestamp) and 'text' reminds them
once, in their own time zone, into this chat - and says it is late if it fires after the bot was off.
'list' / 'cancel' manage theirs; 'prayer_set' (their city, or latitude+longitude) nudges before each
adhan and asks after it; 'prayed' records that they prayed; 'prayer_off' stops the nudges.
Each person's reminders are theirs alone.""",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS)},
            "text": {"type": "string", "description": "set: what to remind them of."},
            "when": {"type": "string", "description": "set: 'in 30m', '21:30', 'tomorrow 08:00', or an ISO timestamp."},
            "timezone": {"type": "string", "description": "IANA zone for a naive time; remembered for next time."},
            "reminder_id": {"type": "string", "description": "cancel: the id from 'list'."},
            "city": {"type": "string", "description": "prayer_set: e.g. cairo, alexandria, riyadh."},
            "method": {"type": "string", "description": "prayer_set: egyptian, mwl, isna, umm_al_qura, karachi."},
            "latitude": {"type": "number", "description": "prayer_set: when the city is not a preset."},
            "longitude": {"type": "number", "description": "prayer_set: when the city is not a preset."},
            "lead_minutes": {"type": "integer", "description": "prayer_set: minutes before the adhan (default 20)."},
            "follow_up_minutes": {"type": "integer", "description": "prayer_set: minutes after it (default 30)."},
            "language": {"type": "string", "description": "'ar' or 'en' for the reminder's own wording."},
            "prayer": {"type": "string", "description": "prayed: fajr, dhuhr, asr, maghrib or isha."},
            "include_done": {"type": "boolean", "description": "list: also show recent fired or cancelled."},
        },
        "required": ["action"],
    },
}

registry.register(
    name="reminder",
    toolset="reminder",
    schema=REMINDER_SCHEMA,
    handler=lambda args, **kw: reminder_tool(**args),
    description="Reminders for this person: one-shot timers and prayer nudges, in their own zone.",
    emoji="⏰",
)
