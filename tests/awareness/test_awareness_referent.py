"""Which thing he means, including when he says not that one but the one before it.

The conversation is built the way a chat builds one: what the assistant delivered, in the order it
delivered it, with small talk in between. A pointing word has to survive the small talk and a
rejection has to land on the thing he named, not on the word he used to refuse it.
"""

from datetime import datetime, timezone

from awareness import focus, meanings, referent
from awareness.model import Conversation, Turn

NOW = datetime(2026, 12, 20, 9, 40, tzinfo=timezone.utc)
LIST = ("ألعاب مجانية الأسبوع ده:\n"
        "- Ghostrunner 2 (Epic)\n"
        "- Sniper Elite 5 (Steam)\n"
        "- Dredge (GOG)")


def _conversation(*turns):
    return Conversation(turns=tuple(Turn(role, text) for role, text in turns))


def _resolve(text, conversation):
    extraction = meanings.read(text, now=NOW, zone="Africa/Cairo")
    return referent.resolve(extraction, focus.build(conversation), conversation=conversation)


def test_it_means_the_list_and_not_the_pleasantry_after_it():
    conversation = _conversation(("user", "هاتلي الألعاب"), ("assistant", LIST), ("assistant", "تحت أمرك."))

    references = _resolve("فكرني بيهم", conversation)

    assert references[0].resolved.label == "ألعاب مجانية الأسبوع ده"
    assert references[0].count == 3


def test_it_reaches_back_across_unrelated_talk():
    conversation = _conversation(
        ("user", "هاتلي الألعاب"), ("assistant", LIST),
        ("user", "اسمك إيه؟"), ("assistant", "هيرميس."),
        ("user", "إنت شغال على إيه؟"), ("assistant", "بساعدك في تنظيم يومك."),
    )

    references = _resolve("ابعتلي نفس الحاجة", conversation)

    assert references[0].resolved.label == "ألعاب مجانية الأسبوع ده"
    assert references[0].turns_back == 4  # counted from the message itself


def test_not_that_one_the_one_before_it_rejects_and_steps_back():
    conversation = _conversation(
        ("user", "إيه الجديد؟"),
        ("assistant", "آخر فيديوهاتك:\n- Docker في ١٠ دقايق (امبارح)\n- Kubernetes من الصفر (قبل امبارح)\n"
                      "- Nginx بالعربي (الأسبوع اللي فات)"),
    )

    references = _resolve("مش عايز الفيديو بتاع امبارح، عايز اللي قبله", conversation)

    assert [(r.text, r.resolved.label, r.rejected) for r in references] == [
        ("مش عايز الفيديو بتاع امبارح", "Docker في ١٠ دقايق (امبارح)", True),
        ("اللي قبله", "Kubernetes من الصفر (قبل امبارح)", False),
    ]


def test_an_ordinal_picks_that_line_of_the_last_message():
    conversation = _conversation(("assistant", LIST))

    references = _resolve("عايز التاني", conversation)

    assert references[0].resolved.label == "Sniper Elite 5 (Steam)"


def test_a_pleasantry_on_the_table_is_not_something_to_point_at():
    references = _resolve("فكرني بيهم بكرة", _conversation(("assistant", "تمام.")))

    assert [reference.resolved for reference in references] == [None]


def test_a_message_that_points_at_nothing_is_not_a_reference():
    conversation = _conversation(("assistant", LIST))

    assert _resolve("الدنيا حر النهاردة", conversation) == ()


def test_the_thing_carried_is_the_newest_one_he_did_not_refuse():
    conversation = _conversation(
        ("assistant", "آخر فيديوهاتك:\n- Docker في ١٠ دقايق (امبارح)\n- Kubernetes من الصفر (قبل امبارح)"),
    )

    references = _resolve("مش عايز الفيديو بتاع امبارح، عايز اللي قبله", conversation)

    assert referent.carried(references).label == "Kubernetes من الصفر (قبل امبارح)"
    assert [reference.resolved.label for reference in referent.rejected(references)] == [
        "Docker في ١٠ دقايق (امبارح)"
    ]


def test_one_message_with_two_lists_keeps_them_apart():
    conversation = _conversation(("assistant", "ألعاب:\n- A\n- B"), ("assistant", "أفلام:\n- C\n- D"))

    assert _resolve("التاني", conversation)[0].resolved.label == "D"
