"""What it learns: only from what he wrote back and what he asked for - nothing else is available."""

from datetime import UTC, datetime

from briefing import interest
from briefing.model import Item

ITEM = Item(source="free_games", key="epic:1000xresist", title="1000xRESIST", tags=("Epic Games",))
OTHER = Item(source="free_games", key="steam:vampire-party", title="Vampire Party", tags=("Steam",))


def test_saying_more_of_something_raises_it_and_less_lowers_it():
    raised = interest.remember({}, "Vampire Party", "more")
    assert raised["term:vampire party"] > 0
    assert interest.remember({}, "Vampire Party", "less")["term:vampire party"] < 0
    # Taking it back cancels the weight instead of leaving a stale preference behind.
    assert "term:vampire party" not in interest.remember(raised, "Vampire Party", "less")


def test_a_weight_stays_bounded_however_often_he_says_it():
    weights = {}
    for _ in range(20):
        weights = interest.remember(weights, "vampire", "more")
    assert weights["term:vampire"] <= interest.MAX_ABS


def test_interest_fades_a_little_each_day():
    faded = interest.decay({"term:vampire": 1.0})
    assert 0 < faded["term:vampire"] < 1.0


def test_a_reply_that_names_an_item_lifts_that_item_and_the_rest_of_the_brief_slips():
    weights, passed = interest.settle({}, [ITEM, OTHER], ["واخد 1000xRESIST دي حلوة"])
    assert weights["term:1000xresist"] > 0
    assert weights.get("source:free_games", 0) > 0
    assert passed == (OTHER.key,)


def test_a_reply_about_nothing_in_the_brief_teaches_nothing():
    before = {"term:vampire": 0.5}
    after, passed = interest.settle(dict(before), [ITEM, OTHER], ["تمام شكرا"])
    assert after == before
    assert passed == ()


def test_silence_is_not_evidence_about_any_item():
    before = {"term:vampire": 0.5}
    after, passed = interest.settle(dict(before), [ITEM, OTHER], [])
    assert after == before and passed == ()


def test_what_he_showed_interest_in_is_what_the_judgement_prompt_gets():
    terms = interest.positives({"term:vampire party": 0.8, "term:indie": 0.3, "source:hn": 0.9})
    assert terms == ("vampire party", "indie")


def test_the_status_line_counts_what_was_learned_and_says_nothing_when_it_is_empty():
    assert interest.describe({}) is None
    assert interest.describe({"term:a": 0.4, "term:b": -0.2}) == "+1 / -1"
