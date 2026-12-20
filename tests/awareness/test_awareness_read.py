"""One message read end to end: what it points at, what it wants, and what it asks for.

The cases that matter are the ones a keyword matcher gets wrong: an hour nobody gave (asked for,
never picked), a day without an hour (asked for, never midnight), a message with a word the layer
did not understand (carried, never acted on), and a message that is only a reference (carried to
the turn). The model is watched, not trusted: a test that should cost nothing fails if the judge is
called at all.
"""

from datetime import datetime, timedelta, timezone

from awareness import read
from awareness.model import ACT, ASK, CARRY, SILENT, Conversation, Turn

NOW = datetime(2026, 12, 20, 9, 40, tzinfo=timezone.utc)  # 11:40 Cairo
CAIRO = "Africa/Cairo"
LIST = ("ألعاب مجانية الأسبوع ده:\n"
        "- Ghostrunner 2 (Epic)\n"
        "- Sniper Elite 5 (Steam)\n"
        "- Dredge (GOG)")


def _no_model(*_args, **_kwargs):
    raise AssertionError("no model may be consulted for this message")


def _conversation(*turns):
    return Conversation(turns=tuple(Turn(role, text) for role, text in turns))


def _read(text, conversation=None, **kwargs):
    return read(text, conversation=conversation, now=NOW, zone=CAIRO, judge_fn=_no_model, **kwargs)


def test_every_day_with_no_hour_asks_for_the_hour_and_never_picks_one():
    reading = _read("فكرني بيهم كل يوم", _conversation(("assistant", LIST)))

    assert reading.kind == ASK
    assert reading.question.missing == "time"
    assert reading.intent.capability == "recurring"
    assert "الساعة كام" in reading.question.text
    assert "when" not in reading.intent.slots and "schedule" not in reading.intent.slots


def test_a_day_with_no_hour_asks_for_the_hour_rather_than_meaning_midnight():
    reading = _read("فكرني بيه بكرة", _conversation(("assistant", LIST)))

    assert reading.kind == ASK
    assert reading.question.text == "بكره الساعة كام؟"


def test_every_day_with_an_hour_is_complete_and_becomes_the_call():
    reading = _read("فكرني بيهم كل يوم الساعة ٧", _conversation(("assistant", LIST)))

    assert reading.kind == ACT
    assert reading.intent.slots["schedule"] == "0 7 * * *"
    assert reading.intent.slots["recurrence"] == "daily"
    assert reading.intent.slots["timezone"] == CAIRO
    assert reading.intent.missing == ()


def test_one_moment_makes_a_one_shot_reminder():
    reading = _read("remind me about it at 7", _conversation(("assistant", LIST)))

    assert reading.kind == ACT
    assert reading.intent.capability == "reminder"
    assert reading.intent.slots["when"].startswith("2026-12-21T07:00")


def test_a_word_the_layer_did_not_understand_stops_it_acting():
    reading = _read("ابعتلي نفس الحاجة على الإيميل", _conversation(("assistant", LIST)))

    assert reading.kind == CARRY
    assert reading.intent is None
    assert reading.references[0].resolved.label == "ألعاب مجانية الأسبوع ده"


def test_a_fresh_scheduled_request_is_left_to_the_turn():
    assert _read("فكرني أشتري اللبن بكرة الصبح").kind == SILENT


def test_a_message_that_points_at_nothing_is_silent():
    assert _read("الدنيا حر النهاردة", _conversation(("assistant", LIST))).kind == SILENT


def test_a_rejection_is_carried_even_with_nothing_to_do_with_it():
    reading = _read("مش عايز الفيديو بتاع امبارح، عايز اللي قبله",
                    _conversation(("assistant", "فيديوهاتك:\n- Docker في ١٠ دقايق (امبارح)\n"
                                                "- Kubernetes من الصفر (قبل امبارح)")))

    assert reading.kind == CARRY
    assert reading.references[0].rejected is True


def test_the_answer_to_the_question_completes_the_same_intent():
    first = _read("فكرني بيهم كل يوم", _conversation(("assistant", LIST)))
    pending = _pending(first)

    answered = _read("٧ الصبح", _conversation(("assistant", LIST)), pending=pending)

    assert answered.kind == ACT
    assert answered.intent.capability == "recurring"
    assert answered.intent.slots["schedule"] == "0 7 * * *"
    assert answered.intent.slots["prompt"].startswith("ألعاب مجانية الأسبوع ده")


def test_a_message_that_is_more_than_an_answer_does_not_count_as_one():
    first = _read("فكرني بيهم كل يوم", _conversation(("assistant", LIST)))
    pending = _pending(first)

    assert _read("٧ الصبح وكمان ابعتلي التقرير", _conversation(("assistant", LIST)),
                 pending=pending).kind != ACT


def test_a_stale_question_is_not_an_open_question():
    first = _read("فكرني بيهم كل يوم", _conversation(("assistant", LIST)))
    pending = _pending(first, asked_at=NOW - timedelta(hours=9))

    assert _read("٧ الصبح", _conversation(("assistant", LIST)), pending=pending).kind != ACT


def test_two_moments_are_settled_by_the_judge_and_never_by_guessing():
    calls = []

    def judge(messages, max_tokens, temperature):
        calls.append(messages)
        return _answer(0)

    reading = read("فكرني بيهم الساعة ٧ وفي مكالمة الساعة ٩", conversation=_conversation(("assistant", LIST)),
                   now=NOW, zone=CAIRO, judge_fn=judge)

    assert reading.judged is True
    assert len(calls) == 1
    assert reading.intent.slots["when"].startswith("2026-12-21T07:00")


def test_a_message_with_two_moments_and_more_beside_them_is_carried_not_acted_on():
    reading = read("فكرني بيهم الساعة ٧ وفي مكالمة الساعة ٩", conversation=_conversation(("assistant", LIST)),
                   now=NOW, zone=CAIRO, judge_fn=lambda *a, **k: None)

    assert reading.kind == CARRY
    assert "when" not in reading.intent.slots  # nothing was chosen for him


def test_a_judge_that_cannot_run_makes_the_layer_ask_instead_of_choosing():
    reading = read("فكرني بيهم الساعة ٧ الساعة ٩", conversation=_conversation(("assistant", LIST)),
                   now=NOW, zone=CAIRO, judge_fn=lambda *a, **k: None)

    assert reading.kind == ASK
    assert reading.question.missing == "time"


def _pending(reading, *, asked_at=None):
    from awareness.pending import Pending

    return Pending(intent=reading.intent, question=reading.question.text, missing=reading.question.missing,
                   language=reading.question.language, asked_at=asked_at or NOW, route={})


class _Choice:
    def __init__(self, content):
        self.message = type("M", (), {"content": content})()


class _Answer:
    def __init__(self, content):
        self.choices = [_Choice(content)]


def _answer(pick):
    import json

    return _Answer(json.dumps({"pick": pick, "why": "the first time"}))
