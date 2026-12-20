"""Private by default; a group share is not a personal one; a refusal looks like a miss."""

import pytest

from gateway.sharing import (ANYONE, PRIVATE, SharingStore, ShareRule, may_disclose)
from gateway.user_scope import GUEST, NOTHING_THERE, Identity, ScopeRefusal, UserScope


def test_private_by_default():
    assert SharingStore.__init__  # store exists
    rule = ShareRule()
    assert rule.scope == PRIVATE
    assert may_disclose(rule, "222") is False


def test_shared_with_anyone_is_visible_to_anyone():
    assert may_disclose(ShareRule(scope=ANYONE), "999") is True


def test_shared_with_people_only_those_people():
    rule = ShareRule(scope="people", people=frozenset({"222"}))
    assert may_disclose(rule, "222") and not may_disclose(rule, "333")


def test_group_share_is_not_a_personal_share():
    rule = ShareRule(scope="group", groups=frozenset({"fam"}))
    assert may_disclose(rule, "222", group_id="fam") is True
    assert may_disclose(rule, "222") is False           # asked directly: no
    assert may_disclose(rule, "222", group_id="work") is False


def test_store_roundtrip_and_default(tmp_path):
    store = SharingStore(tmp_path)
    assert store.rule_for("notes.md").scope == PRIVATE
    store.share_with_group("notes.md", "fam")
    assert store.rule_for("notes.md").groups == frozenset({"fam"})
    store.make_private("notes.md")
    assert store.rule_for("notes.md").scope == PRIVATE


def test_refusal_reads_exactly_like_a_miss(tmp_path):
    scope = UserScope(Identity("telegram", "222", GUEST), base=tmp_path)
    with pytest.raises(ScopeRefusal) as caught:
        scope.guard("memory")
    assert str(caught.value) == NOTHING_THERE
    assert "مسموح" not in str(caught.value)


def test_probe_is_silent(tmp_path):
    scope = UserScope(Identity("telegram", "222", GUEST), base=tmp_path)
    assert scope.probe("memory") is None
