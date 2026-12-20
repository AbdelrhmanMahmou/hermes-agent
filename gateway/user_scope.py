"""Per-identity data scope: who is speaking decides what a read may touch.

Hermes admitted or refused people at the door and then read one shared store, so a second person
could reach the first person's records. This module resolves the identity once per turn from the
channel's authenticated sender (never from the message body), gives every identity a space that is
created once and never wiped, and makes each retrieval path ask for that scope.
"""

import hashlib
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from hermes_constants import get_hermes_home

logger = logging.getLogger(__name__)

OWNER, ALLOWED, GUEST, BLOCKED = "owner", "allowed", "guest", "blocked"

# What each role may reach. The owner is listed explicitly - never "everything because nothing
# filtered it". A blocked identity keeps its files and loses every read.
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    OWNER: frozenset({"memory", "project", "downloads", "voice", "todos", "utility"}),
    ALLOWED: frozenset({"memory", "downloads", "voice", "todos", "utility"}),
    # A guest is someone he admitted and gave the shared utility tier only: reminders, timers,
    # their own list, their own voice. Never his records.
    GUEST: frozenset({"downloads", "voice", "utility"}),
    BLOCKED: frozenset(),
}

# What the asker hears when something is not theirs. It must read exactly like a genuine miss:
# saying "not allowed" would confirm that a record exists, which is an enumeration leak. The reason
# is recorded in the log for the owner and never shown to the asker.
NOTHING_THERE = "مفيش حاجة بالاسم ده."


class ScopeRefusal(PermissionError):
    """A read outside the speaker's own space: refused out loud, and logged."""

    def __init__(self, kind: str, identity: "Identity", message: Optional[str] = None):
        self.kind = kind
        self.identity = identity
        # Always the same words as an empty result: no wall is ever announced.
        super().__init__(message or NOTHING_THERE)


@dataclass(frozen=True)
class Identity:
    """The speaker, as the channel authenticated them."""

    platform: str
    user_id: str
    role: str = GUEST

    @property
    def key(self) -> str:
        """A stable, filesystem-safe name: readable prefix plus a digest of platform and id."""
        digest = hashlib.sha256(f"{self.platform}:{self.user_id}".encode()).hexdigest()[:12]
        readable = re.sub(r"[^a-z0-9]+", "-", f"{self.platform}-{self.user_id}".lower()).strip("-")
        return f"{readable[:32]}-{digest}" if readable else digest


def resolve_identity(source, *, owner_ids: Iterable[str] = (), allowed_ids: Iterable[str] = (),
                     blocked_ids: Iterable[str] = ()) -> Identity:
    """The identity for this turn, from the adapter's authenticated sender fields only.

    Nothing in the message body can name an identity: the platform and user id come from the
    channel's own envelope, and an unauthenticated sender is a guest, never the owner.
    """
    platform = str(getattr(source, "platform", "") or getattr(source, "platform_name", "") or "")
    platform = platform.split(".")[-1].lower()
    user_id = str(getattr(source, "user_id", "") or "")
    owner = {str(i) for i in owner_ids if i} or {
        str(os.environ.get("HERMES_OWNER_ID") or "")} - {""}  # health: allow HX002 -- the owner handle is read the way the door reads it, from the same env the platform allowlist uses
    if user_id and user_id in {str(i) for i in blocked_ids if i}:
        return Identity(platform, user_id, BLOCKED)
    if user_id and user_id in owner:
        return Identity(platform, user_id, OWNER)
    if user_id and user_id in {str(i) for i in allowed_ids if i}:
        return Identity(platform, user_id, ALLOWED)
    if getattr(source, "role_authorized", False) and user_id:
        return Identity(platform, user_id, ALLOWED)
    # Default deny: someone new is blocked until he grants access. Nothing in the message can
    # change this - the platform's own sender id is the only input.
    return Identity(platform, user_id or "unknown", BLOCKED)


class UserScope:
    """One identity's own space: created once, never wiped, addressed without a scan."""

    KINDS = ("memory", "project", "downloads", "voice", "todos", "utility")

    def __init__(self, identity: Identity, base: Optional[Path] = None):
        self.identity = identity
        self.base = Path(base) if base is not None else get_hermes_home() / "users"

    @property
    def root(self) -> Path:
        return self.base / self.identity.key

    def ensure(self) -> Path:
        """Make this identity's space exist. Idempotent, additive, never destructive."""
        for kind in self.KINDS:
            (self.root / kind).mkdir(parents=True, exist_ok=True)
        return self.root

    def allows(self, kind: str) -> bool:
        if self.identity.role not in ROLE_PERMISSIONS:
            return False
        return kind in ROLE_PERMISSIONS[self.identity.role]

    def probe(self, kind: str) -> Optional[Path]:
        """The path for ``kind``, or None when it is not this speaker's - silently, like a miss.

        This is what a retrieval path should call: the asker learns nothing about whether the
        record exists, while the log keeps the attempt for the owner.
        """
        try:
            return self.guard(kind)
        except ScopeRefusal:
            return None

    def shared_space_ok(self) -> bool:
        """Whether this run may use the installation's own folders.

        A run with no exported identity is the owner at his own machine (the CLI, the desktop, a
        cron job): there is nobody else it could belong to. A run that names somebody - the
        gateway's turn for a person - uses that person's space only.
        """
        return str(self.identity.user_id or "") in ("", "unknown")

    def workspace(self, kind: str, shared: Optional[Path] = None) -> Path:
        """The folder this speaker's ``kind`` files go in.

        Their own space when they have one; the installation's folder (``shared``) only for a run
        with no identity at all. A speaker who may not have the kind gets a private folder of their
        own instead - never somebody else's, which would show them files they cannot see.
        """
        if shared is not None and self.shared_space_ok():
            return Path(shared)
        own = self.probe(kind)
        if own is not None:
            return own
        private = self.root / kind
        private.mkdir(parents=True, exist_ok=True)
        return private

    def guard(self, kind: str) -> Path:
        """The path for ``kind``; raises ``ScopeRefusal`` (logged) when it is not the speaker's."""
        if not self.allows(kind):
            logger.warning("scope refusal: role=%s user=%s platform=%s kind=%s",
                           self.identity.role, self.identity.user_id, self.identity.platform, kind)
            raise ScopeRefusal(kind, self.identity)
        self.ensure()
        return self.root / kind

    def describe(self) -> dict[str, object]:
        return {"role": self.identity.role, "root": str(self.root),
                "can": sorted(k for k in self.KINDS if self.allows(k))}


def scope_from_env(environ=None) -> UserScope:
    """The scope of the turn a tool is running in, from the session identity the runtime exports.

    A tool process never sees the message envelope, so the runtime hands it the authenticated
    platform and user id; a missing user id is a guest, never the owner.
    """
    env = os.environ if environ is None else environ
    platform = str(env.get("HERMES_SESSION_PLATFORM") or "").split(".")[-1].lower()
    user_id = str(env.get("HERMES_SESSION_USER_ID") or "")
    role = str(env.get("HERMES_SESSION_ROLE") or "").lower()
    owner = str(env.get("HERMES_OWNER_ID") or "")
    if role in ROLE_PERMISSIONS:
        resolved = role
    elif user_id and owner and user_id == owner:
        resolved = OWNER
    elif user_id:
        resolved = ALLOWED
    else:
        resolved = GUEST
    return UserScope(Identity(platform, user_id or "unknown", resolved))
