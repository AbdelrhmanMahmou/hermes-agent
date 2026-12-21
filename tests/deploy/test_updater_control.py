"""The deploy control bot: who may command it, what a command is, and what it replies."""

import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "deploy_updater", Path(__file__).resolve().parents[2] / "deploy" / "updater.py"
)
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
        assert (Path(updater.REPO) / argv[0]).is_file(), (name, argv[0])
