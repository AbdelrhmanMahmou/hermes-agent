"""A voice reply goes out once: audio or text, not both with the same words (#voice-double)."""

from gateway.platforms.base import should_send_text_alongside_voice as decide


def test_voice_note_in_voice_note_out_no_text_copy():
    assert decide(tts_played=True, text_content="أهلاً يا عبدالرحمن", caption_delivered=False,
                  voice_only=False) is False


def test_spoken_reply_asked_for_in_words_is_voice_only():
    assert decide(tts_played=True, text_content="تم. الملف جاهز.", caption_delivered=False,
                  voice_only=False) is False


def test_plain_text_turn_has_no_audio_and_sends_text():
    assert decide(tts_played=False, text_content="تم رفع الملف", caption_delivered=False,
                  voice_only=False) is True


def test_a_link_rides_along_as_its_own_message():
    assert decide(tts_played=True, text_content="الرابط: https://example.com/x",
                  caption_delivered=False, voice_only=False) is True


def test_a_code_to_copy_rides_along():
    assert decide(tts_played=True, text_content="الكود 483920", caption_delivered=False,
                  voice_only=False) is True


def test_caption_already_carried_the_words():
    assert decide(tts_played=True, text_content="أي نص", caption_delivered=True,
                  voice_only=False) is False


def test_attachments_only_reply_never_repeats_text():
    assert decide(tts_played=True, text_content="ملفك", caption_delivered=False,
                  voice_only=True) is False


def test_failed_synthesis_falls_back_to_text_only():
    assert decide(tts_played=False, text_content="تعذر توليد الصوت، دي الرسالة",
                  caption_delivered=False, voice_only=False) is True
