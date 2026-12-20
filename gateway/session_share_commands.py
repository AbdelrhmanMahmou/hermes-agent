"""``/share`` and ``/unshare``: the owner marks a note shareable from the chat he is in.

The store and its rules live in ``gateway/sharing.py``; the words are in
``gateway/share_command.py``. This is only the seam that hands a messaging command its identity,
the owner's memory root and the store that belongs to the owner's own space.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class GatewayShareMixin:
    def _share_store_root(self, source: Any):
        """The owner's own space: the same root ``gateway/platforms/base.py`` reads sharing from."""
        from gateway.guest_tier import owner_ids
        from gateway.user_scope import UserScope, resolve_identity
        config = self._share_config()
        platform_key = self._share_platform_key(source)
        return UserScope(resolve_identity(source, owner_ids=owner_ids(config, platform_key)))

    def _share_config(self) -> dict:
        from gateway.run import _load_gateway_config
        try:
            return _load_gateway_config()
        except Exception:  # a share outside the gateway: no config, and nothing to judge by it
            logger.debug("share: no gateway config", exc_info=True)
            return {}

    def _share_platform_key(self, source: Any) -> str:
        from gateway.run import _platform_config_key
        try:
            return _platform_config_key(source.platform)
        except Exception:  # an unknown platform: its own name is the best key there is
            logger.debug("share: no platform config key", exc_info=True)
            return str(getattr(source, "platform", "") or "")

    async def _handle_share_command(self, event) -> str:
        """``/share <note> anyone|people <id>…|group|private`` and ``/unshare <note>``."""
        from gateway.platforms.reply_context import memory_root
        from gateway.share_command import handle_share
        from gateway.sharing import SharingStore
        source = event.source
        config = self._share_config()
        platform_key = self._share_platform_key(source)
        role = self._turn_role(config, source, platform_key)
        scope = self._share_store_root(source)
        args = event.get_command_args() or ""
        if (event.get_command() or "") == "unshare":
            args = f"{args} private"
        from gateway.people import FILE_NAME as PEOPLE_FILE, PeopleRegistry
        from gateway.share_audit import FILE_NAME, ShareAudit
        return handle_share(
            args, role=role, source=source, memory_root=memory_root(),
            store=SharingStore(scope.root),
            chat_id=str(getattr(source, "chat_id", "") or ""),
            chat_type=str(getattr(source, "chat_type", "") or ""),
            audit=ShareAudit(scope.root / FILE_NAME),
            actor=str(getattr(source, "user_id", "") or ""),
            registry=PeopleRegistry(scope.root / PEOPLE_FILE),
        )
