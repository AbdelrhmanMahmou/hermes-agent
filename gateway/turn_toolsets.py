"""Who is speaking this turn, and what the turn may be built with.

Split out of ``gateway/run_turn.py``, which was over its line cap: these three methods are one
subject - the role the sender holds on their platform, the toolsets that role is built from, and
the tools the owner granted that speaker by name. The list is decided here, at assembly, so
nothing downstream has to ask whether a caller may use a tool it was given.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from gateway.session import SessionSource

logger = logging.getLogger(__name__)


class TurnToolsetsMixin:
    """The role and toolset decisions, as a mixin so ``GatewayTurnMixin`` keeps its ``self``."""

    def _turn_role(self, user_config: dict, source: SessionSource, platform_key: str) -> str:
        """Who is speaking on ``source``: the owner, a guest, or a blocked sender.

        The admission verdict is the gateway's own (allowlist, pairing, adapter role); the identity
        itself is read from the channel's authenticated envelope. A sender the gate never admitted
        is blocked even if a turn somehow reaches here.
        """
        from gateway.guest_tier import role_for_source
        try:
            authorized = self._is_user_authorized_for_source(source)
        except Exception:
            logger.debug("admission check failed for %s; treating the sender as blocked",
                         getattr(source, "user_id", ""), exc_info=True)
            authorized = False
        return role_for_source(source, user_config, platform_key, authorized=authorized)

    def _resolve_turn_toolsets(self, user_config: dict, source: SessionSource, platform_key: str,
                               role: Optional[str] = None):
        """``(enabled_toolsets, disabled_toolsets)`` for an agent run on ``source``.

        The sender's role decides the list here, at assembly: a guest is built from the shared
        utility tier, a blocked sender from nothing, and only the owner gets the configured
        toolsets. Nothing downstream has to ask whether this caller may use a tool it was given.
        """
        from agent.skill_utils import parse_config_string_list
        from gateway.guest_tier import toolsets_for_turn
        enabled = self._resolve_enabled_toolsets_for_source(user_config, source, platform_key)
        disabled = parse_config_string_list((user_config.get("agent") or {}).get("disabled_toolsets")) or None
        if role is None:
            role = self._turn_role(user_config, source, platform_key)
        granted = self._granted_tools(user_config, platform_key, source, role)
        return toolsets_for_turn(role, enabled, disabled, granted_tools=granted)

    def _granted_tools(self, user_config: dict, platform_key: str, source: SessionSource, role: str) -> list[str]:
        """The tools the owner granted this speaker by name (a tool grant is its own grant)."""
        if role == "owner":
            return []
        try:
            from gateway.guest_tier import granted_tools_for, owner_space
            from gateway.sharing import SharingStore
            space = owner_space(user_config, platform_key)
            if space is None:
                return []
            from gateway.people import FILE_NAME as PEOPLE_FILE, PeopleRegistry, canonical_viewer
            registry = PeopleRegistry(space.root / PEOPLE_FILE)
            viewer = canonical_viewer(str(getattr(source, "platform", "") or ""),
                                      str(getattr(source, "user_id", "") or ""), registry)
            return granted_tools_for(SharingStore(space.root), viewer)
        except Exception:
            logger.debug("tool grant lookup failed for %s", getattr(source, "user_id", ""), exc_info=True)
            return []
