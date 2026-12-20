"""A tool process resolves the speaker from the exported session identity, never from content."""

from gateway.user_scope import ALLOWED, GUEST, OWNER, scope_from_env


def test_owner_from_env():
    scope = scope_from_env({"HERMES_SESSION_PLATFORM": "telegram",
                            "HERMES_SESSION_USER_ID": "111", "HERMES_OWNER_ID": "111"})
    assert scope.identity.role == OWNER


def test_other_user_is_not_the_owner():
    scope = scope_from_env({"HERMES_SESSION_PLATFORM": "telegram",
                            "HERMES_SESSION_USER_ID": "222", "HERMES_OWNER_ID": "111"})
    assert scope.identity.role == ALLOWED


def test_no_user_id_is_a_guest():
    assert scope_from_env({}).identity.role == GUEST


def test_explicit_role_wins():
    scope = scope_from_env({"HERMES_SESSION_USER_ID": "222", "HERMES_SESSION_ROLE": "blocked"})
    assert scope.probe("memory") is None
