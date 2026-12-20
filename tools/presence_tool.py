"""Turn the "he has gone quiet" check-in on or off, from the chat, for the speaker only."""

import json
import os
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home
from gateway.presence_checkin import PresenceIndex, PresenceStore
from tools.registry import registry, tool_error

# ``schema["parameters"]`` is what the registry emits (OpenAI function shape); a bare JSON Schema
# reached the model with no parameters, so ``action`` could never be passed.
PRESENCE_SCHEMA = {
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["status", "enable", "disable"],
                       "description": "status, enable, or disable the check-in."},
        },
        "required": ["action"],
    },
}


def _base() -> Path:
    """The presence folder for this install, with an override only for a test or a second set."""
    override = os.environ.get("HERMES_PRESENCE_DIR")  # health: allow HX002 -- a test/second-set override, not a behavioural setting
    return Path(override) if override else get_hermes_home() / "presence"


def _identity() -> tuple[str, str, str]:
    platform = (os.environ.get("HERMES_SESSION_PLATFORM") or "").split(".")[-1].lower()
    user_id = os.environ.get("HERMES_SESSION_USER_ID") or ""
    chat_id = os.environ.get("HERMES_SESSION_CHAT_ID") or ""
    return f"{platform}-{user_id}", platform, chat_id


def presence_tool(action: str = "status") -> str:
    """Read or change this speaker's check-in setting."""
    key, platform, chat_id = _identity()
    if not platform or key.endswith("-"):
        return tool_error("مش عارف مين بيكلمني، فمش هغيّر إعداد شخصي.")
    store = PresenceStore(_base() / key)
    if action == "enable":
        store.set_enabled(True)
        state = store.load()
        state.platform, state.chat_id = platform, chat_id
        store.save(state)
        PresenceIndex(_base()).add(key, platform, chat_id)
        return json.dumps({"success": True, "enabled": True,
                           "note": "هبقى أطمّن عليك لو غبت، بصوت، وبنت كلام على طول الغيبة."},
                          ensure_ascii=False)
    if action == "disable":
        store.set_enabled(False)
        PresenceIndex(_base()).remove(key)
        return json.dumps({"success": True, "enabled": False,
                           "note": "قفلتها. مش هبعت حاجة من نفسي."}, ensure_ascii=False)
    state = store.load()
    return json.dumps({"success": True, "enabled": state.enabled,
                       "last_message_at": state.last_message_at,
                       "last_checkin_at": state.last_checkin_at,
                       "waiting_for_answer": state.unanswered}, ensure_ascii=False)


registry.register(
    name="presence",
    toolset="presence",
    schema=PRESENCE_SCHEMA,
    handler=lambda args, **kw: presence_tool(action=args.get("action", "status")),
    description="Turn the quiet-hours check-in on or off for this speaker.",
)
