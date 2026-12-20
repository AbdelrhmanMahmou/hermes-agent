"""A guest gets the utility tier and nothing that reads his records."""

from gateway.guest_tier import UTILITY_TOOLSETS, toolsets_for_role
from gateway.user_scope import ALLOWED, BLOCKED, GUEST, OWNER


def test_guest_gets_the_utility_tier():
    assert toolsets_for_role(GUEST) == UTILITY_TOOLSETS


def test_owner_is_not_restricted():
    assert toolsets_for_role(OWNER) == () and toolsets_for_role(ALLOWED) == ()


def test_blocked_gets_nothing():
    assert toolsets_for_role(BLOCKED) == ()
    assert GUEST not in ("", None)


def test_the_tier_holds_no_owner_capability():
    forbidden = {"file", "terminal", "browser", "memory", "session_search", "skills",
                 "code_execution", "delegation", "computer_use", "kanban", "image_gen",
                 "video_gen", "video_production", "connections", "project", "discord"}
    assert not (set(UTILITY_TOOLSETS) & forbidden)
