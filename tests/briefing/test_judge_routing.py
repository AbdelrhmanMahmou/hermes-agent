"""The judge asks the routing table which model to use, instead of taking whatever it was given."""

import pytest

from briefing import judge
from agent.model_routing import Candidate, tier_of


def _config(monkeypatch, routes):
    """Stand in for auxiliary.<task> config: {task: (model, provider)}."""

    def fake(task):
        model, provider = routes.get(task, ("", ""))
        return {"model": model, "provider": provider}

    monkeypatch.setattr("agent.auxiliary_client._get_auxiliary_task_config", fake)


def test_the_cheaper_side_task_model_wins(monkeypatch):
    _config(
        monkeypatch,
        {
            "monitor": ("claude-opus-4-5", "anthropic"),
            "compression": ("claude-haiku-4-5", "anthropic"),
        },
    )
    assert judge._route_for_judging().get("model") == "claude-haiku-4-5"


def test_an_unpriced_route_never_wins_over_a_priced_one(monkeypatch):
    _config(
        monkeypatch,
        {
            "monitor": ("some-unknown-model", "custom"),
            "title_generation": ("claude-haiku-4-5", "anthropic"),
        },
    )
    assert judge._route_for_judging().get("model") == "claude-haiku-4-5"


def test_nothing_configured_keeps_the_callers_own_route(monkeypatch):
    _config(monkeypatch, {})
    assert judge._route_for_judging() == {}


def test_the_call_carries_the_model_the_table_chose(monkeypatch):
    seen = {}

    def fake_call_llm(**kwargs):
        seen.update(kwargs)
        return "response"

    _config(
        monkeypatch,
        {
            "monitor": ("claude-opus-4-5", "anthropic"),
            "compression": ("claude-haiku-4-5", "anthropic"),
        },
    )
    monkeypatch.setattr("agent.auxiliary_client.call_llm", fake_call_llm)
    judge._cheap_call([{"role": "user", "content": "x"}], 320, 0)
    assert seen["model"] == "claude-haiku-4-5", seen
    assert seen["task"] == "monitor"


@pytest.mark.parametrize(
    "model,tier",
    [
        ("claude-haiku-4-5", "cheap"),
        ("gpt-4o-mini", "cheap"),
        ("gemini-3-flash", "cheap"),
        ("claude-opus-4-5", "frontier"),
        ("something-nobody-knows", "standard"),
    ],
)
def test_the_family_tiers(model, tier):
    assert tier_of(model) == tier
