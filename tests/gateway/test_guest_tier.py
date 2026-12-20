"""A guest gets the utility tier and nothing that reads his records."""

from gateway.guest_tier import UTILITY_TOOLSETS, toolsets_for_role
from gateway.user_scope import ALLOWED, BLOCKED, GUEST, OWNER


def test_guest_gets_the_utility_tier():
    assert toolsets_for_role(GUEST) == UTILITY_TOOLSETS


def test_only_the_owner_is_unrestricted():
    assert toolsets_for_role(OWNER) is None
    # Someone the gateway admitted is not the owner: the shared tier, never the whole toolset.
    assert toolsets_for_role(ALLOWED) == UTILITY_TOOLSETS


def test_blocked_gets_nothing():
    # ``()`` is "no tools", and it must not be read as "no restriction" (which is ``None``).
    assert toolsets_for_role(BLOCKED) == ()
    assert toolsets_for_role(BLOCKED) is not None


def test_an_unknown_role_gets_nothing():
    assert toolsets_for_role("") == ()


def test_the_tier_holds_no_owner_capability():
    forbidden = {"file", "terminal", "browser", "memory", "session_search", "skills",
                 "code_execution", "delegation", "computer_use", "kanban", "image_gen",
                 "video_gen", "video_production", "connections", "project", "discord"}
    assert not (set(UTILITY_TOOLSETS) & forbidden)
