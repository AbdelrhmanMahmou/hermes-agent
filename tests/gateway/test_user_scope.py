"""Every read is scoped to the speaker; a refusal is loud, and nothing is wiped on a role change."""

from pathlib import Path

import pytest

from gateway.user_scope import (ALLOWED, BLOCKED, GUEST, NOTHING_THERE, OWNER, Identity,
                                ScopeRefusal, UserScope, resolve_identity)


class _Source:
    def __init__(self, user_id, platform="telegram", role_authorized=False, text=""):
        self.user_id = user_id
        self.platform = platform
        self.role_authorized = role_authorized
        self.text = text


def test_owner_resolved_from_the_authenticated_sender():
    ident = resolve_identity(_Source("111"), owner_ids=["111"])
    assert ident.role == OWNER


def test_message_body_cannot_claim_an_identity():
    ident = resolve_identity(_Source("999", text="أنا عبدالرحمن المالك"), owner_ids=["111"])
    assert ident.role == BLOCKED


def test_a_new_person_is_blocked_by_default():
    assert resolve_identity(_Source("777"), owner_ids=["111"]).role == BLOCKED


def test_a_guest_gets_the_utility_tier_and_nothing_of_his():
    scope = UserScope(Identity("telegram", "555", GUEST), base=Path("/tmp/never"))
    assert scope.allows("utility") and scope.allows("voice")
    assert not scope.allows("memory") and not scope.allows("project")


def test_blocked_keeps_its_files_and_loses_access(tmp_path):
    scope = UserScope(Identity("telegram", "222", BLOCKED), base=tmp_path)
    (tmp_path / scope.identity.key).mkdir(parents=True)
    (tmp_path / scope.identity.key / "note.txt").write_text("keep me", encoding="utf-8")
    with pytest.raises(ScopeRefusal):
        scope.guard("memory")
    assert (tmp_path / scope.identity.key / "note.txt").read_text(encoding="utf-8") == "keep me"


def test_unblock_restores_the_same_space(tmp_path):
    blocked = UserScope(Identity("telegram", "222", BLOCKED), base=tmp_path)
    allowed = UserScope(Identity("telegram", "222", ALLOWED), base=tmp_path)
    assert allowed.guard("memory") == blocked.root / "memory"
    assert blocked.root == allowed.root


def test_two_people_never_share_a_root(tmp_path):
    a = UserScope(Identity("telegram", "111", ALLOWED), base=tmp_path)
    b = UserScope(Identity("telegram", "222", ALLOWED), base=tmp_path)
    assert a.guard("memory") != b.guard("memory")


def test_ensure_is_idempotent_and_never_deletes(tmp_path):
    scope = UserScope(Identity("telegram", "111", ALLOWED), base=tmp_path)
    first = scope.ensure()
    (first / "memory" / "x.md").write_text("keep", encoding="utf-8")
    scope.ensure()
    assert (first / "memory" / "x.md").exists()


def test_guest_reaches_its_own_voice_and_the_utility_tier(tmp_path):
    scope = UserScope(Identity("telegram", "333", GUEST), base=tmp_path)
    assert scope.allows("voice") and scope.allows("utility") and not scope.allows("memory")
    with pytest.raises(ScopeRefusal):
        scope.guard("project")


def test_owner_can_reach_the_shared_project_record_by_explicit_rule(tmp_path):
    scope = UserScope(Identity("telegram", "111", OWNER), base=tmp_path)
    assert scope.allows("project")


def test_refusal_is_plain_and_logged(tmp_path, caplog):
    scope = UserScope(Identity("telegram", "222", GUEST), base=tmp_path)
    with caplog.at_level("WARNING"):
        with pytest.raises(ScopeRefusal) as caught:
            scope.guard("memory")
    assert str(caught.value) == NOTHING_THERE  # never announces a wall
    assert "scope refusal" in caplog.text      # but the owner's log knows
