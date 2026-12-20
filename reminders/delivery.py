"""Handing a fired reminder to the chat it was set from.

A reminder fires outside any turn, so this uses the same outbound path the rest of the gateway
does: a messaging platform goes through the shared sender (the live adapter when the gateway holds
one, the standalone sender otherwise), and a local or desktop chat goes through the gateway's own
local-chat delivery. The route is what the turn recorded when the reminder was set - never
something a later message can name.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

# Surfaces with no push transport of their own: they are delivered into the local chat's history.
LOCAL_PLATFORMS = frozenset({"", "local", "desktop", "web", "tui", "cli"})


def target_for(route: dict[str, Any]) -> Optional[str]:
    """``platform:chat_id`` (plus ``:thread_id``), or None when the route is incomplete."""
    platform = str(route.get("platform") or "").strip().lower()
    chat_id = str(route.get("chat_id") or "").strip()
    if not platform or not chat_id or platform in LOCAL_PLATFORMS:
        return None
    thread_id = str(route.get("thread_id") or "").strip()
    return f"{platform}:{chat_id}:{thread_id}" if thread_id else f"{platform}:{chat_id}"


def deliver(route: dict[str, Any], text: str) -> tuple[bool, Optional[str]]:
    """Send one reminder to its chat; ``(delivered, error)``."""
    if not str(text or "").strip():
        return False, "empty reminder text"
    if str(route.get("platform") or "").strip().lower() in LOCAL_PLATFORMS:
        return _deliver_local(route, text)
    target = target_for(route)
    if target is None:
        return False, "the reminder has no chat to go to"
    try:
        from gateway.outbound.send import send_message_tool
        raw = send_message_tool({"target": target, "message": text})
    except Exception as err:  # a sender that cannot load is a failed delivery, not a crashed tick
        logger.warning("reminder delivery to %s failed to start: %s", target, err, exc_info=True)
        return False, f"{type(err).__name__}: {err}"
    try:
        result = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except ValueError:
        result = {}
    if isinstance(result, dict) and result.get("success"):
        return True, None
    error = (result or {}).get("error") if isinstance(result, dict) else None
    return False, str(error or "the sender did not confirm delivery")


def _deliver_local(route: dict[str, Any], text: str) -> tuple[bool, Optional[str]]:
    chat_id = str(route.get("chat_id") or "").strip()
    if not chat_id:
        return False, "the reminder has no local chat to go to"
    try:
        from gateway.session_cron import deliver_to_local_chat
        from hermes_constants import get_hermes_home
        error = deliver_to_local_chat(get_hermes_home(), chat_id, text)
    except Exception as err:
        logger.warning("local reminder delivery to %s failed: %s", chat_id, err, exc_info=True)
        return False, f"{type(err).__name__}: {err}"
    return (error is None), error
