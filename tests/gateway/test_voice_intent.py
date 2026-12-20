"""The reply register is inferred from the turn, not matched from a keyword."""

from gateway.platforms.voice_intent import (copyable_part, infer_reply_register, speakable_part)


def reg(**kw):
    kw.setdefault("message_type", "text")
    return infer_reply_register(**kw)


def test_voice_note_in_voice_out():
    assert reg(message_type="voice") == "voice"


def test_asking_to_hear_it_in_arabic_is_voice():
    assert reg(user_text="قولي إيه اللي حصل في الاجتماع") == "voice"


def test_asking_to_hear_it_in_english_is_voice():
    assert reg(user_text="read it to me please") == "voice"


def test_copy_request_is_text():
    assert reg(user_text="اكتبها لي") == "text"


def test_voice_streak_keeps_voice_without_any_keyword():
    assert reg(user_text="طيب وبعدين", voice_streak=2) == "voice"


def test_away_from_screen_after_voice_is_voice():
    assert reg(user_text="اشرحلي الموضوع", voice_streak=1, away_from_screen=True) == "voice"


def test_plain_text_turn_stays_text():
    assert reg(user_text="ابعت الملف") == "text"


def test_explicit_text_wins():
    assert reg(message_type="voice", explicit_text=True) == "text"


def test_explicit_voice_wins_over_plain_text():
    assert reg(explicit_voice=True) == "voice"


def test_speakable_part_drops_links_and_codes():
    body = "الملف جاهز\nhttps://example.com/x\nالكود 483920\nوشكراً"
    assert speakable_part(body) == "الملف جاهز\nوشكراً"
    assert copyable_part(body) == "https://example.com/x\nالكود 483920"


def test_copyable_part_empty_when_only_words():
    assert copyable_part("أهلاً يا عبدالرحمن") == ""
