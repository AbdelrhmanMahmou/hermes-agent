"""One way in for a schedule that is already decided: the awareness layer's hand-off.

The hour question ("is now a moment to reach him?") belongs to the awareness layer. This module is
the receiving end of that answer: a fully-formed spec becomes a reminder exactly as written, and a
spec that is not complete is refused with the fields it is missing - never filled in by preference,
never read in a zone nobody stated.

The spec:
    {"text": "...",                       # what to say
     "zone": "Africa/Cairo",              # the speaker's own zone (or "timezone")
     "when": "2026-12-21T07:00:00",       # one moment, OR:
     "repeat": {"kind": "daily", "time": "07:00"}}
Optional: "language" ("ar"/"en"), "route" ({"platform","chat_id","thread_id"}). Anything else is
refused rather than ignored, so a caller cannot believe a field took effect when it did not.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any, Optional

from reminders import schedule as schedule_mod
from reminders import store as store_mod

logger = logging.getLogger(__name__)

SPEC_FIELDS = frozenset({"text", "zone", "timezone", "when", "repeat", "language", "route"})


def _route_from_turn() -> dict[str, Any]:
    try:
        from gateway.session_context import get_session_env
        return {"platform": get_session_env("HERMES_SESSION_PLATFORM", ""),
                "chat_id": str(get_session_env("HERMES_SESSION_CHAT_ID", "") or ""),
                "thread_id": str(get_session_env("HERMES_SESSION_THREAD_ID", "") or "") or None}
    except Exception:
        logger.debug("api._route_from_turn swallowed an exception", exc_info=True)
        return {}


def create_schedule(spec: Any, *, scope=None, route: Optional[dict[str, Any]] = None,
                    now: Optional[datetime] = None) -> dict[str, Any]:
    """Store one fully-formed schedule for this speaker; returns the record.

    Raises ``SpecRefused`` when the spec is incomplete or names something this cannot honour, and
    ``ScopeRefusal`` for a speaker with no space of their own. It never falls back to a default
    zone, a default moment or a default chat: those are the caller's to state.
    """
    if not isinstance(spec, dict):
        raise schedule_mod.SpecRefused("الجدول لازم يتبعت كحقول، مش نص.")
    unknown = sorted(set(spec) - SPEC_FIELDS)
    if unknown:
        raise schedule_mod.SpecRefused("حقول مش معروفة في الجدول: " + ", ".join(unknown) + ".", tuple(unknown))
    zone = str(spec.get("zone") or spec.get("timezone") or "").strip()
    if not zone:
        raise schedule_mod.SpecRefused("الجدول محتاج توقيت صاحبه ('zone').", ("zone",))
    if scope is None:
        from gateway.user_scope import scope_from_env
        scope = scope_from_env()
    store = store_mod.ReminderStore.for_scope(scope)
    identity = {"platform": scope.identity.platform, "user_id": scope.identity.user_id,
                "role": scope.identity.role, "key": scope.identity.key}
    record = schedule_mod.build_record(
        text=str(spec.get("text") or ""), zone=zone, identity=identity,
        route=dict(route or spec.get("route") or _route_from_turn()),
        now=now or datetime.now(UTC), when=str(spec.get("when") or ""),
        repeat=spec.get("repeat"), language=str(spec.get("language") or "ar"))
    with store.edit() as data:
        data["identity"] = identity
        data["timezone"] = zone
        data.setdefault("reminders", []).append(record)
    return record
