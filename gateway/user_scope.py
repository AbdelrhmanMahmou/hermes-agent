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

logger = logging.getLogger(__name__)

OWNER, ALLOWED, GUEST, BLOCKED = "owner", "allowed", "guest", "blocked"

# What each role may reach. The owner is listed explicitly - never "everything because nothing
# filtered it". A blocked identity keeps its files and loses every read.
ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    OWNER: frozenset({"memory", "project", "downloads", "voice", "todos"}),
    ALLOWED: frozenset({"memory", "downloads", "voice", "todos"}),
    GUEST: frozenset({"voice"}),
    BLOCKED: frozenset(),
}

# One plain sentence per refused kind; the user reads it, the log keeps the reason.
REFUSALS = {
    "memory": "مش مسموح: الذاكرة دي بتاعة حد تاني.",
    "project": "مش مسموح: سجل الشغل ده مش بتاعك.",
    "downloads": "مش مسموح: سجل التحميلات ده بتاع حد تاني.",
    "voice": "مش مسموح: إعدادات الصوت دي مش متاحة ليك.",
    "todos": "مش مسموح: قائمة الشغل دي بتاعة حد تاني.",
}
DEFAULT_REFUSAL = "مش مسموح: البيانات دي مش متاحة ليك."


class ScopeRefusal(PermissionError):
    """A read outside the speaker's own space: refused out loud, and logged."""

    def __init__(self, kind: str, identity: "Identity", message: Optional[str] = None):
        self.kind = kind
        self.identity = identity
        super().__init__(message or REFUSALS.get(kind, DEFAULT_REFUSAL))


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
    owner = {str(i) for i in owner_ids if i} or {str(os.environ.get("HERMES_OWNER_ID") or "")} - {""}
    if user_id and user_id in {str(i) for i in blocked_ids if i}:
        return Identity(platform, user_id, BLOCKED)
    if user_id and user_id in owner:
        return Identity(platform, user_id, OWNER)
    if user_id and user_id in {str(i) for i in allowed_ids if i}:
        return Identity(platform, user_id, ALLOWED)
    if getattr(source, "role_authorized", False) and user_id:
        return Identity(platform, user_id, ALLOWED)
    return Identity(platform, user_id or "unknown", GUEST)


class UserScope:
    """One identity's own space: created once, never wiped, addressed without a scan."""

    KINDS = ("memory", "project", "downloads", "voice", "todos")

    def __init__(self, identity: Identity, base: Optional[Path] = None):
        self.identity = identity
        self.base = Path(base) if base is not None else Path.home() / ".hermes" / "users"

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

    def guard(self, kind: str) -> Path:
        """The path for ``kind``, or a refusal: never an empty result standing in for a denial."""
        if not self.allows(kind):
            logger.warning("scope refusal: role=%s user=%s platform=%s kind=%s",
                           self.identity.role, self.identity.user_id, self.identity.platform, kind)
            raise ScopeRefusal(kind, self.identity)
        self.ensure()
        return self.root / kind

    def describe(self) -> dict[str, object]:
        return {"role": self.identity.role, "root": str(self.root),
                "can": sorted(k for k in self.KINDS if self.allows(k))}
