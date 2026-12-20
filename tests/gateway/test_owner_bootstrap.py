"""An install cannot quietly treat its owner as a guest."""

from types import SimpleNamespace

from gateway.guest_tier import role_for_source
from gateway.owner_bootstrap import NO_OWNER_WARNING, no_owner_warning, record_owner_from_home

CONFIG = {"platforms": {"telegram": {"home_channel": {"platform": "telegram", "chat_id": "1001"}}}}


def dm(user_id, chat_id=None):
    return SimpleNamespace(platform="telegram", user_id=str(user_id),
                           chat_id=str(chat_id or user_id), chat_type="dm")


def test_the_boot_log_says_it_when_nobody_is_the_owner(monkeypatch, tmp_path):
    monkeypatch.delenv("HERMES_OWNER_ID", raising=False)
    assert no_owner_warning({}, "telegram") == NO_OWNER_WARNING
    assert "guest" in NO_OWNER_WARNING


def test_a_configured_home_channel_counts_as_an_owner(monkeypatch):
    monkeypatch.delenv("HERMES_OWNER_ID", raising=False)
    assert no_owner_warning(CONFIG, "telegram") == ""


def test_his_first_message_from_his_home_chat_records_him(monkeypatch, tmp_path):
    monkeypatch.delenv("HERMES_OWNER_ID", raising=False)
    env = tmp_path / ".env"
    env.write_text("OTHER=1\n", encoding="utf-8")
    assert record_owner_from_home(dm("1001"), CONFIG, "telegram", env_path=env) == "1001"
    assert "HERMES_OWNER_ID=1001" in env.read_text(encoding="utf-8")
    assert "OTHER=1" in env.read_text(encoding="utf-8")
    # recorded once, and the install is no longer fail-closed for him
    assert record_owner_from_home(dm("1001"), CONFIG, "telegram", env_path=env) is None
    assert role_for_source(dm("1001"), CONFIG, "telegram", authorized=True) == "owner"


def test_nobody_else_can_become_the_owner(monkeypatch, tmp_path):
    monkeypatch.delenv("HERMES_OWNER_ID", raising=False)
    env = tmp_path / ".env"
    assert record_owner_from_home(dm("2002"), CONFIG, "telegram", env_path=env) is None
    group = SimpleNamespace(platform="telegram", user_id="2002", chat_id="1001", chat_type="group")
    assert record_owner_from_home(group, CONFIG, "telegram", env_path=env) is None
    assert not env.exists()
