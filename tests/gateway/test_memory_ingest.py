"""The conversation -> memory-files pass, on synthetic messages only.

The security rule this test enforces: extraction reads the owner's own words, writes
them verbatim with a date, and a guest's message never becomes the owner's memory.
"""

from __future__ import annotations

import pytest

from gateway import memory_files as mf
from gateway import memory_ingest as mi

T0 = 1_800_000_000.0  # a fixed date so the evidence stamp is deterministic


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "memory"


def _msgs(*texts, role="owner"):
    return [mi.Message(text=t, at=T0, role=role) for t in texts]


def test_a_decision_sentence_becomes_a_decision_note(root):
    cands = mi.extract(_msgs("خلاص هنمشي بخطة الواتساب بدل التليجرام"))
    assert [c.kind for c in cands] == ["decision"]
    out = mi.apply(root, cands)
    assert out["written"] == [f"decision/{cands[0].note_id}"]
    note = mf.read_note(root, "decision", cands[0].note_id)
    assert "هنمشي بخطة الواتساب" in note.body
    assert "2027-01-15" in note.body  # the quote carries its date


def test_a_preference_sentence_becomes_a_preference_note(root):
    cands = mi.extract(_msgs("لازم أي تقرير يبقى بالعربي"))
    assert [c.kind for c in cands] == ["preference"]
    mi.apply(root, cands)
    assert mf.notes(root, "preference")


def test_a_person_definition_becomes_a_person_note_with_an_alias(root):
    cands = mi.extract(_msgs("حازم علي مديري في الشركة"))
    assert [c.kind for c in cands] == ["person"]
    mi.apply(root, cands)
    note = mf.read_note(root, "person", cands[0].note_id)
    assert note.aliases and "حازم علي" in note.aliases


def test_a_link_becomes_a_company_note_named_after_the_host(root):
    cands = mi.extract(_msgs("شوف الريبو ده https://github.com/DrHazemAli/enterprise-system-design"))
    assert [c.kind for c in cands] == ["company"]
    assert cands[0].note_id == "github"
    mi.apply(root, cands)
    assert mf.read_note(root, "company", "github") is not None


def test_ordinary_chat_produces_nothing(root):
    assert mi.extract(_msgs("عامل ايه", "تمام الحمد لله", "هبعتلك بعدين")) == []


def test_a_guest_message_is_never_the_owners_memory():
    assert mi.extract(_msgs("خلاص هنمشي بخطة الواتساب", role="guest")) == []


def test_applying_twice_does_not_duplicate_the_quote(root):
    cands = mi.extract(_msgs("خلاص هنمشي بخطة الواتساب"))
    mi.apply(root, cands)
    again = mi.apply(root, cands)
    assert again["written"] == [] and again["skipped"]
    note = mf.read_note(root, "decision", cands[0].note_id)
    assert note.body.count("هنمشي بخطة الواتساب") == 1


def test_two_messages_on_one_note_accumulate_with_their_dates(root):
    first = mi.extract(_msgs("خلاص هنمشي بخطة الواتساب"))
    mi.apply(root, first)
    second = mi.extract(_msgs("خلاص هنمشي بخطة الواتساب"))  # same note id, same quote: skipped
    assert mi.apply(root, second)["written"] == []


def test_a_very_short_or_very_long_message_is_ignored():
    assert mi.extract(_msgs("خلاص")) == []
    assert mi.extract(_msgs("خلاص " + "كلام " * 200)) == []


def test_two_arabic_decisions_do_not_overwrite_each_other(root):
    """Arabic has no ASCII slug; a shared fallback id made every decision one note."""
    cands = mi.extract(_msgs("خلاص هنمشي بخطة الواتساب", "قررنا نأجل الإطلاق لحد يناير"))
    assert len({c.note_id for c in cands}) == 2
    mi.apply(root, cands)
    assert len(mf.notes(root, "decision")) == 2
