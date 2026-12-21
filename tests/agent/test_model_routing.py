"""The routing table: one test per row, and the two rules that keep the price down."""

import pytest

from agent.model_routing import DEFAULT, ROUTES, Candidate, choose, route_for

# Prices the chooser sees in these tests: cheap < standard < frontier.
PRICES = {"tiny": 0.10, "small": 0.50, "mid": 3.00, "big": 15.00, "huge": 60.00}
CANDIDATES = [
    Candidate("tiny", "cheap"),
    Candidate("small", "cheap"),
    Candidate("mid", "standard"),
    Candidate("big", "frontier"),
    Candidate("huge", "frontier"),
]


def price(model, provider=""):
    return PRICES.get(model)


@pytest.mark.parametrize("task_class", ["cache_hit", "parsed"])
def test_the_deterministic_rows_never_call_a_model(task_class):
    decision = choose(task_class, CANDIDATES, price=price)
    assert decision.model is None
    assert decision.deterministic is True


@pytest.mark.parametrize("task_class", ["classify", "summarize", "extract", "title"])
def test_the_cheap_rows_take_the_cheapest_capable_model(task_class):
    decision = choose(task_class, CANDIDATES, price=price)
    assert decision.model == "tiny", decision.reason
    assert decision.deterministic is False


@pytest.mark.parametrize("task_class", ["chat", "tools"])
def test_the_standard_rows_never_go_below_standard(task_class):
    decision = choose(task_class, CANDIDATES, price=price)
    assert decision.model == "mid", decision.reason


def test_the_code_row_takes_the_cheapest_frontier_model_not_a_cheaper_weaker_one():
    decision = choose("code", CANDIDATES, price=price)
    assert decision.model == "big", decision.reason


def test_an_unknown_class_falls_to_the_default_tier_and_not_to_the_cheapest():
    assert route_for("something-new") is DEFAULT
    decision = choose("something-new", CANDIDATES, price=price)
    assert decision.model == "mid", decision.reason


def test_a_candidate_with_no_known_price_never_beats_a_priced_one():
    decision = choose(
        "classify",
        [Candidate("unpriced", "cheap"), Candidate("small", "cheap")],
        price=price,
    )
    assert decision.model == "small", decision.reason


def test_nothing_priced_keeps_the_callers_order():
    decision = choose(
        "classify",
        [Candidate("a", "cheap"), Candidate("b", "cheap")],
        price=lambda _m, _p="": None,
    )
    assert decision.model == "a"
    assert "known price" in decision.reason


def test_no_capable_candidate_returns_no_model_rather_than_a_weaker_one():
    decision = choose("code", [Candidate("tiny", "cheap")], price=price)
    assert decision.model is None
    assert "frontier" in decision.reason


def test_every_row_is_reachable_by_name():
    for name in ROUTES:
        assert choose(name, CANDIDATES, price=price).reason


def test_the_decision_carries_the_whole_route_of_the_model_it_chose():
    candidates = [
        Candidate(
            "mid", "standard", "openai", "https://api.example/v1", "sk-x", "responses"
        ),
        Candidate("other", "standard", "anthropic", "https://other.example", "sk-y"),
    ]
    decision = choose("chat", candidates, price=price)
    assert decision.model == "mid"
    assert decision.candidate is candidates[0]
    assert decision.route() == {
        "provider": "openai",
        "base_url": "https://api.example/v1",
        "api_key": "sk-x",
        "api_mode": "responses",
    }


def test_a_deterministic_decision_has_no_route_to_hand_anywhere():
    decision = choose("cache_hit", CANDIDATES, price=price)
    assert decision.candidate is None and decision.route() == {}
