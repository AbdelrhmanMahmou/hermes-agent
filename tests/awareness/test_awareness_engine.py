"""The layer on the turn's path: a question that ends it, and a note that rides it.

This is the part that has to be true in a running gateway, so it is tested through the same entry
point the gateway calls, with a real store in a throwaway home: the question is written down before
it is sent, the answer completes it, and nothing ever touches the real profile.
"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from awareness import before_turn, note_for
from awareness.engine import read
from awareness.model import Conversation, Turn

NOW = datetime(2026, 12, 20, 9, 40, tzinfo=timezone.utc)
LIST = ("ألعاب مجانية الأسبوع ده:\n- Ghostrunner 2 (Epic)\n- Sniper Elite 5 (Steam)\n- Dredge (GOG)")


class _Event:
    internal = False

    def __init__(self, text):
        self.text = text


class _Source:
    platform = "whatsapp"
    user_id = "+201227269960"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / ".hermes"))
    return tmp_path


def _history(*turns):
    return [{"role": role, "content": text} for role, text in turns]


def test_a_question_ends_the_turn_and_is_remembered_for_the_answer(home):
    asked = before_turn(_Event("فكرني بيهم كل يوم"), _Source(), _history(("assistant", LIST)),
                        now=NOW, zone="Africa/Cairo")

    assert asked.ends_turn is True
    assert "الساعة كام" in asked.question
    answered = before_turn(_Event("٧ الصبح"), _Source(), _history(("assistant", LIST)),
                           now=NOW, zone="Africa/Cairo")
    assert answered.ends_turn is False
    assert "cronjob_manage" in answered.note
    assert "0 7 * * *" in answered.note


def test_the_note_rides_the_turn_and_names_what_it_replaced(home):
    outcome = before_turn(_Event("ابعتلي نفس الحاجة على الإيميل"), _Source(),
                          _history(("assistant", LIST)), now=NOW, zone="Africa/Cairo")

    assert outcome.note.startswith("[what he means]")
    assert "ألعاب مجانية الأسبوع ده" in outcome.note
    assert "1 turn back" in outcome.note


def test_a_question_is_written_down_before_it_is_sent(home):
    before_turn(_Event("فكرني بيهم كل يوم"), _Source(), _history(("assistant", LIST)),
                now=NOW, zone="Africa/Cairo")

    from awareness import pending
    from gateway.user_scope import UserScope
    from awareness.engine import _identity

    stored = pending.load(UserScope(_identity(_Source())), now=NOW)
    assert stored is not None
    assert stored.missing == "time"
    assert stored.intent.capability == "recurring"


def test_a_note_never_repeats_the_whole_message():
    reading = read("فكرني بيهم", conversation=Conversation(turns=(Turn("assistant", LIST),)),
                   now=NOW, zone="Africa/Cairo", judge_fn=lambda *a, **k: None)

    assert len(note_for(reading)) < 400
    assert "Dredge" not in note_for(reading)
