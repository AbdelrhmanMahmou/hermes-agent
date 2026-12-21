"""The deploy control bot: who may command it, what a command is, and what it replies."""

import importlib.util
from pathlib import Path

UPDATER = Path(__file__).resolve().parents[2] / "deploy" / "updater.py"
SPEC = importlib.util.spec_from_file_location("deploy_updater", UPDATER)
updater = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(updater)


class FakeTelegram:
    def __init__(self):
        self.sent = []

    def send(self, chat_id, text):
        self.sent.append((chat_id, text))


def message(user_id, text, chat_id=7):
    return {"from": {"id": user_id}, "chat": {"id": chat_id}, "text": text}


def test_parse_command_takes_known_names_and_the_bot_suffix():
    assert updater.parse_command("/update") == "update"
    assert updater.parse_command("/update@hermes_deploy_bot now") == "update"
    assert updater.parse_command("  /Status ") == "status"
    assert updater.parse_command("/deploy") is None
    assert updater.parse_command("update") is None


def test_an_allowlisted_sender_runs_a_command_and_a_stranger_does_not():
    tg, ran = FakeTelegram(), []
    runner = lambda name: ran.append(name) or (0, "ok")
    assert (
        updater.handle(message(42, "/status"), tg, frozenset({42}), runner=runner)
        is True
    )
    assert (
        updater.handle(message(43, "/status"), tg, frozenset({42}), runner=runner)
        is False
    )
    assert ran == ["status"]
    assert len(tg.sent) == 2


def test_an_empty_allowlist_answers_nobody():
    tg = FakeTelegram()
    assert updater.handle(message(42, "/update"), tg, frozenset()) is False
    assert tg.sent == []


def test_an_unknown_command_lists_the_four():
    tg = FakeTelegram()
    assert updater.handle(message(42, "/deploy"), tg, frozenset({42})) is True
    listed = tg.sent[0][1]
    assert all(
        f"/{name}" in listed for name in ("updatedev", "update", "rollback", "status")
    )


def test_a_failing_command_is_reported_with_its_exit_code():
    tg = FakeTelegram()
    runner = lambda name: (2, "gate failed at: lint")
    assert (
        updater.handle(message(42, "/update"), tg, frozenset({42}), runner=runner)
        is False
    )
    assert "exited 2" in tg.sent[-1][1]
    assert "gate failed at: lint" in tg.sent[-1][1]


def test_chunks_respect_the_message_limit():
    parts = updater.chunks("\n".join(f"line {i}" for i in range(2000)), limit=1000)
    assert all(len(part) <= 1000 for part in parts)
    assert "".join(parts).count("line ") == 2000


def test_every_command_runs_a_script_that_exists():
    for name, argv in updater.COMMANDS.items():
        assert (updater.repo_dir() / argv[0]).is_file(), (name, argv[0])


ENV_VARS = (
    "HERMES_REPO_DIR",
    "HERMES_TELEGRAM_API",
    "HERMES_DEPLOY_TIMEOUT",
    "HERMES_DEPLOY_ADMIN_IDS",
    "TELEGRAM_CONTROL_TOKEN",
)


def test_the_module_imports_with_no_environment_set(monkeypatch):
    """The import needs nothing from the environment: a missing variable must not break it."""
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    spec = importlib.util.spec_from_file_location("deploy_updater_noenv", UPDATER)
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert (fresh.repo_dir() / "deploy" / "updater.py").is_file()


def test_the_repo_dir_is_read_when_it_is_used_not_when_the_module_loads(monkeypatch, tmp_path):
    """A value captured at import would be the launch environment's; the container's is read live."""
    monkeypatch.setenv("HERMES_REPO_DIR", str(tmp_path))
    assert updater.repo_dir() == tmp_path
    monkeypatch.delenv("HERMES_REPO_DIR")
    assert updater.repo_dir() == Path(updater.__file__).resolve().parent.parent
