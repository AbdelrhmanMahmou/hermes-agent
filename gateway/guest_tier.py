"""The shared utility tier: what an admitted guest may use, and nothing of the owner's.

A guest gets the general-assistant capabilities that work on their own space or on the open web.
Everything that reads his records, runs code, drives his accounts or spends money stays out - the
list here is the whole surface, so a new tool is off for guests until it is added deliberately.
"""

from gateway.user_scope import ALLOWED, BLOCKED, GUEST, OWNER

UTILITY_TOOLSETS: tuple[str, ...] = (
    "prayer",         # their own city's times, computed locally
    "cronjob",        # their own scheduled tasks, scoped to their chat
    "reminder",       # their own timers and prayer nudges, in their own space
    "todo",           # their own list
    "search",         # the open web
    "web",            # search and page extraction
    "media_download",  # their own downloads and history
    "tts",            # their own voice output
    "voice",          # their own voice settings
    "vision",         # analyse an image they sent
    "clarify",        # ask them a question
)

ROLE_TOOLSETS: dict[str, tuple[str, ...]] = {
    OWNER: (),            # empty means no restriction: the owner gets the configured toolset
    ALLOWED: (),
    GUEST: UTILITY_TOOLSETS,
    BLOCKED: (),          # nothing at all
}


def toolsets_for_role(role: str) -> tuple[str, ...]:
    """The toolset restriction for a role; an empty tuple means no restriction."""
    return ROLE_TOOLSETS.get(role, ())
