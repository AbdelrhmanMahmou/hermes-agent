"""The owner has to exist before he can be treated as one.

Fail-closed is the right default: with no owner configured nobody is the owner and every caller
gets the shared utility tier. But a bot that silently treats its owner as a guest is a bug, not a
safe default, so this module does two things about it:

* :func:`no_owner_warning` is said plainly in the boot log while nobody is the owner;
* :func:`record_owner_from_home` records him the first time he writes in the chat the installation
  already calls his home - his own DM chat, the one the gateway delivers his notices to. Nobody
  else can trigger it: a stranger is not in that chat, and a group message never counts.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, Optional

from gateway.guest_tier import owner_ids

logger = logging.getLogger(__name__)

ENV_KEY = "HERMES_OWNER_ID"

NO_OWNER_WARNING = (
    "No owner is configured for this gateway: every caller is treated as a guest and gets the "
    "shared utility tier only (no memory, no files, no shell, no accounts). Send one message from "
    "your own DM chat in the platform's home channel - it is recorded as the owner - or set "
    "HERMES_OWNER_ID to your own id."
)


def owner_env_path() -> Path:
    from hermes_constants import get_hermes_home
    return Path(get_hermes_home()) / ".env"


def home_chat_ids(config: Optional[dict] = None, platform_key: str = "") -> frozenset[str]:
    """The chats this platform already treats as his home."""
    platforms = (config or {}).get("platforms") or {}
    if not isinstance(platforms, dict):
        return frozenset()
    block = platforms.get(platform_key) or {}
    home = block.get("home_channel") if isinstance(block, dict) else None
    if not isinstance(home, dict):
        return frozenset()
    return frozenset(str(home[key]) for key in ("chat_id", "user_id") if home.get(key))


def no_owner_warning(config: Optional[dict] = None, platform_key: str = "") -> str:
    """The boot line to say, or ``""`` when an owner is already configured."""
    if owner_ids(config, platform_key) or home_chat_ids(config, platform_key):
        return ""
    return NO_OWNER_WARNING


def _write_owner(user_id: str, path: Path) -> None:
    """Record the owner id in the profile's .env, keeping every other line as it was."""
    line = f"{ENV_KEY}={user_id}"
    try:
        existing = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        existing = []
    kept, replaced = [], False
    for row in existing:
        if row.strip().startswith(f"{ENV_KEY}="):
            if not replaced:
                kept.append(line)
                replaced = True
            continue
        kept.append(row)
    if not replaced:
        kept.append(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(kept).rstrip("\n") + "\n", encoding="utf-8")
    os.replace(tmp, path)


def record_owner_from_home(source: Any, config: Optional[dict] = None, platform_key: str = "",
                           *, env_path: Optional[Path] = None) -> Optional[str]:
    """Record ``source``'s sender as the owner when he writes from his own home chat.

    Returns the recorded id, or None when nothing changed: an owner is already configured, the
    message is not a DM, or the chat is not the platform's home channel.
    """
    if str(os.environ.get(ENV_KEY) or "").strip():
        return None  # already recorded, durably, in the profile's .env
    user_id = str(getattr(source, "user_id", "") or "")
    if not user_id or str(getattr(source, "chat_type", "") or "") != "dm":
        return None
    home = home_chat_ids(config, platform_key)
    if not home or str(getattr(source, "chat_id", "") or "") not in home:
        return None
    try:
        _write_owner(user_id, env_path or owner_env_path())
    except OSError:
        logger.warning("Could not record the owner id; the install stays fail-closed", exc_info=True)
        return None
    os.environ[ENV_KEY] = user_id
    logger.info("Recorded the owner from his home chat on %s: %s", platform_key or "the platform", user_id)
    return user_id
