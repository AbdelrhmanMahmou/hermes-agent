"""The shared utility tier: what an admitted guest may use, and nothing of the owner's.

A guest gets the general-assistant capabilities that work on their own space or on the open web.
Everything that reads his records, runs code, drives his accounts or spends money stays out - the
list here is the whole surface, so a new tool is off for guests until it is added deliberately.

Two things decide what a turn is built with: :func:`role_for_source` (who is speaking) and
:func:`toolsets_for_turn` (the tool list that role may be assembled with). The tier is applied
there, to the list itself - never by asking each tool afterwards whether this caller may use it.
"""

import logging
import os
from typing import Any, Iterable, Optional

from gateway.user_scope import ALLOWED, BLOCKED, GUEST, OWNER, resolve_identity

logger = logging.getLogger(__name__)

UTILITY_TOOLSETS: tuple[str, ...] = (
    "prayer",         # their own city's times, computed locally
    "cronjob",        # their own scheduled tasks, scoped to their chat
    "reminder",       # their own timers and prayer nudges, in their own space
    "free_games",     # public store feeds; the daily setting is their own
    "brief",          # public sources, their own schedule and their own learning
    "todo",           # their own list
    "search",         # the open web
    "web",            # search and page extraction
    "media_download",  # their own downloads and history
    "tts",            # their own voice output
    "voice",          # their own voice settings
    "vision",         # analyse an image they sent
    "clarify",        # ask them a question
)

# ``None`` = no restriction at all (the owner); ``()`` = no tools (a blocked sender). The two used
# to share the empty tuple, which made "blocked" read as "unrestricted" the moment it was wired to
# a real tool list - a stranger would have been handed every tool. They are distinct now.
ROLE_TOOLSETS: dict[str, Optional[tuple[str, ...]]] = {
    OWNER: None,
    ALLOWED: UTILITY_TOOLSETS,  # admitted, but not the owner: the shared tier, not his records
    GUEST: UTILITY_TOOLSETS,
    BLOCKED: (),
}


def toolsets_for_role(role: str) -> Optional[tuple[str, ...]]:
    """The toolset restriction for a role; ``None`` means no restriction, ``()`` means no tools."""
    return ROLE_TOOLSETS.get(role, ())


# --- Who is speaking, and what the turn may be built with ---------------------------------------

def owner_ids(config: Optional[dict] = None, platform_key: str = "") -> frozenset[str]:
    """The owner's own handles on a platform: ``HERMES_OWNER_ID`` (comma-separated) and the home
    channel the gateway delivers his notices to - its ``user_id``, and its ``chat_id`` (in a DM
    home the chat id IS the person; in a group home it matches no sender and decides nothing)."""
    # health: allow HX002 -- the owner handle is read the way the door reads it, from the same env the platform allowlist uses
    ids = {part.strip() for part in str(os.environ.get("HERMES_OWNER_ID") or "").split(",") if part.strip()}
    platforms = (config or {}).get("platforms") or {}
    if isinstance(platforms, dict):
        block = platforms.get(platform_key) or {}
        home = block.get("home_channel") if isinstance(block, dict) else None
        if isinstance(home, dict):
            for key in ("user_id", "chat_id"):
                value = home.get(key)
                if value:
                    ids.add(str(value))
    return frozenset(ids)


def role_for_source(source: Any, config: Optional[dict] = None, platform_key: str = "",
                    *, authorized: Optional[bool] = None) -> str:
    """The role this sender's turn runs as: the owner, a guest, or blocked.

    The identity comes from the channel's authenticated envelope only (``gateway/user_scope``),
    never from the message text. Whether the message was let in at all is the gate's verdict
    (allowlist, pairing, adapter role): someone it admitted who is not the owner is a guest, and
    someone it did not admit is blocked - never the owner.
    """
    identity = resolve_identity(source, owner_ids=owner_ids(config, platform_key))
    if identity.role == OWNER:
        return OWNER
    if authorized is None:
        authorized = getattr(source, "role_authorized", False) is True
    return GUEST if authorized else BLOCKED


def identity_for_source(source: Any, config: Optional[dict] = None, platform_key: str = ""):
    """The speaker's ``Identity``, with the owner's own handles taken from the configuration."""
    return resolve_identity(source, owner_ids=owner_ids(config, platform_key))


def owner_space(config: Optional[dict] = None, platform_key: str = ""):
    """The owner's own space (his share rules live there), or None when nobody is the owner."""
    ids = sorted(owner_ids(config, platform_key))
    if not ids:
        return None
    from gateway.user_scope import Identity, UserScope
    return UserScope(Identity(str(platform_key or ""), ids[0], OWNER))


def granted_tools_for(store, viewer_id: str) -> list[str]:
    """The tools the owner granted this person by name, and nothing else.

    A tool grant is its own grant: granting ``read_file`` gives that one tool, never the file
    toolset, and granting a note or a folder never adds a tool.
    """
    if store is None or not viewer_id:
        return []
    from gateway.sharing import TOOL, may_disclose
    out = []
    for name, rule in store.grants(TOOL).items():
        if may_disclose(rule, viewer_id):
            out.append(name)
    return sorted(set(out))


def guest_toolsets(enabled: Optional[list[str]], disabled: Optional[list[str]],
                   *, quiet_mode: bool = True) -> list[str]:
    """The utility toolsets that sit wholly inside what this platform already enables.

    A toolset whose every tool the platform already gives the owner is a toolset a guest may have;
    one that would add a tool the platform did not enable is left out, so the tier never widens
    the owner's own configuration. Plugin, MCP and post-update toolsets are not on the list and
    are therefore off for a guest by default.
    """
    from tools.toolsets import _select_tool_names, resolve_toolset
    platform_tools = _select_tool_names(list(enabled) if enabled is not None else None, disabled, quiet_mode)
    keep: list[str] = []
    for name in UTILITY_TOOLSETS:
        tools = set(resolve_toolset(name))
        if tools and tools <= platform_tools:
            keep.append(name)
    return keep


def toolsets_for_turn(role: str, enabled: Optional[list[str]], disabled: Optional[list[str]],
                      *, quiet_mode: bool = True,
                      granted_tools: Iterable[str] = ()) -> tuple[Optional[list[str]], Optional[list[str]]]:
    """``(enabled, disabled)`` as *role* may have them, for the turn that is about to be assembled.

    This is the whole enforcement point for the tool list: a guest's agent is built from the
    utility tier only, a blocked sender's from nothing, and the owner's from the configuration.
    """
    restriction = toolsets_for_role(role)
    if restriction is None:
        return enabled, disabled
    if not restriction:
        return [], disabled
    toolsets = guest_toolsets(enabled, disabled, quiet_mode=quiet_mode)
    toolsets += _granted_toolsets(granted_tools)
    return toolsets, disabled


def _granted_toolsets(tools: Iterable[str]) -> list[str]:
    """One runtime toolset per granted tool: the tier plus exactly what was granted, by name."""
    names: list[str] = []
    for tool in tools or ():
        name = f"granted-{tool}"
        if name in names:
            continue
        from tools.toolsets import TOOLSETS, create_custom_toolset
        if name not in TOOLSETS:
            create_custom_toolset(name, f"One tool the owner granted by name: {tool}", [str(tool)])
        names.append(name)
    return names
