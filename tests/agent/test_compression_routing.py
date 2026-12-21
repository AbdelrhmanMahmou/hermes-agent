"""Compression asks the routing table for its model, and only takes a route its lane can certify."""

import pytest

from agent import auxiliary_client as aux
from agent import compression_routing


def _config(monkeypatch, routes):
    """Stand in for auxiliary.<task> config: {task: dict}."""
    monkeypatch.setattr(
        aux, "_get_auxiliary_task_config", lambda task: dict(routes.get(task, {}))
    )


CERTIFIED = {
    "provider": "anthropic",
    "model": "claude-haiku-4-5",
    "reasoning_effort": "none",
}


def test_a_certified_cheaper_side_task_route_is_adopted(monkeypatch):
    _config(monkeypatch, {"monitor": CERTIFIED})
    provider, model, *_rest = aux._resolve_task_provider_model("compression")
    assert (provider, model) == ("anthropic", "claude-haiku-4-5")


def test_a_route_whose_lane_cannot_be_certified_is_never_adopted(monkeypatch):
    _config(
        monkeypatch, {"monitor": {"provider": "anthropic", "model": "claude-haiku-4-5"}}
    )
    provider, model, *_ = aux._resolve_task_provider_model("compression")
    assert model != "claude-haiku-4-5", (provider, model)


def test_compression_naming_its_own_model_is_not_overruled(monkeypatch):
    _config(
        monkeypatch,
        {
            "compression": {"provider": "anthropic", "model": "claude-sonnet-4-5"},
            "monitor": CERTIFIED,
        },
    )
    provider, model, *_ = aux._resolve_task_provider_model("compression")
    assert model == "claude-sonnet-4-5", (provider, model)


def test_the_lane_certifies_the_route_the_table_picked(monkeypatch):
    _config(monkeypatch, {"monitor": CERTIFIED})
    lane = aux.resolve_compression_fast_lane("anthropic", "claude-haiku-4-5")
    assert lane.certified_non_reasoning is True
    assert lane.reasoning_config == {"enabled": False, "effort": "none"}


def test_the_lane_refuses_a_route_it_did_not_pick(monkeypatch):
    _config(monkeypatch, {"monitor": CERTIFIED})
    lane = aux.resolve_compression_fast_lane("anthropic", "claude-opus-4-5")
    assert lane.certified_non_reasoning is False
    assert lane.reasoning_config is None


def test_no_certified_candidate_means_no_routing_at_all(monkeypatch):
    _config(
        monkeypatch,
        {"title_generation": {"provider": "anthropic", "model": "claude-haiku-4-5"}},
    )
    assert compression_routing.routed_route() is None
    lane = aux.resolve_compression_fast_lane("anthropic", "claude-haiku-4-5")
    assert lane.certified_non_reasoning is False
