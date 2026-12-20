"""The reply register is a model decision over the turn, never a phrase list."""

import asyncio
import json

from gateway.platforms import voice_intent
from gateway.platforms.voice_intent import copyable_part, mirror_last_turn, speakable_part


def decide(**kw):
    kw.setdefault("turns", [])
    kw.setdefault("current_text", "")
    return asyncio.run(voice_intent.decide_reply_register(**kw))


class _Resp:
    def __init__(self, content):
        self.content = content


def _patch(monkeypatch, content):
    async def fake(**kwargs):
        return _Resp(content)
    monkeypatch.setattr("agent.auxiliary_client.async_call_llm", fake)


def test_model_decides_voice(monkeypatch):
    _patch(monkeypatch, json.dumps({"register": "voice", "why": "he spoke"}))
    assert decide(current_text="طيب اشرحلي")[0] == "voice"


def test_model_decides_text(monkeypatch):
    _patch(monkeypatch, json.dumps({"register": "text", "why": "he is copying"}))
    assert decide(current_text="ابعتلي اللينك")[0] == "text"


def test_unparseable_answer_mirrors_his_last_form(monkeypatch):
    _patch(monkeypatch, "sure, voice I guess")
    turns = [{"role": "user", "form": "voice", "text": "السلام عليكم"}]
    assert decide(turns=turns, current_text="وبعدين؟")[0] == "voice"


def test_model_failure_never_blocks_a_reply(monkeypatch):
    async def boom(**kwargs):
        raise RuntimeError("no provider")
    monkeypatch.setattr("agent.auxiliary_client.async_call_llm", boom)
    assert decide(message_type="voice", current_text="أي حاجة")[0] == "voice"


def test_mirror_prefers_the_message_form():
    assert mirror_last_turn([], "voice") == "voice"
    assert mirror_last_turn([{"role": "user", "form": "text"}], "text") == "text"


def test_no_phrase_list_left_in_the_module():
    source = open(voice_intent.__file__, encoding="utf-8").read()
    assert "قولي" not in source and "مش عايز أقرا" not in source
    assert "_ASK_VOICE" not in source and "_ASK_TEXT" not in source


def test_speakable_part_drops_links_and_codes():
    body = "الملف جاهز\nhttps://example.com/x\nالكود 483920\nوشكراً"
    assert speakable_part(body) == "الملف جاهز\nوشكراً"
    assert copyable_part(body) == "https://example.com/x\nالكود 483920"
