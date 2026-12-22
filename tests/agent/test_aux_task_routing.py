"""Every auxiliary task the routing table classes as cheap runs on the provider's fast model.

The step that decides this is ``_main_route_target`` - step 1 of the auxiliary route resolution, the
one that otherwise hands an aux call the main (big) model. One test per task, because the point is
that each task actually routes, not that a table exists.
"""

import pytest

from agent import auxiliary_client as aux
from agent import model_routing

MAIN = "claude-opus-4-5"
FAST = "claude-haiku-4-5"

CHEAP_TASKS = sorted(aux._FAST_MODEL_TASKS)


def _runtime(provider="anthropic", model=MAIN):
    return {
        "provider": provider,
        "model": model,
        "base_url": "",
        "api_key": "",
        "api_mode": "",
    }


def _route(monkeypatch, task, *, fast=FAST, config=None):
    """The real step-1 with the provider catalog and the task config stood in for."""
    monkeypatch.setattr(
        aux,
        "_get_aux_model_for_provider",
        lambda provider, prefer_fast=False: fast if prefer_fast else "",
    )
    monkeypatch.setattr(aux, "_get_auxiliary_task_config", lambda task: dict(config or {}))
    return aux._main_route_target(_runtime(), task)


@pytest.mark.parametrize("task", CHEAP_TASKS)
def test_a_cheap_aux_task_runs_on_the_fast_model(monkeypatch, task):
    provider, model, *_ = _route(monkeypatch, task)
    assert model == FAST
    assert provider == "anthropic"


@pytest.mark.parametrize(
    "task", ["vision", "curator", "background_review", "a_task_with_no_row"]
)
def test_a_task_without_a_cheap_row_keeps_the_main_model(monkeypatch, task):
    _provider, model, *_ = _route(monkeypatch, task)
    assert model == MAIN


def test_compression_is_not_flipped_by_the_generic_step(monkeypatch):
    """Compression adopts a route only when its lane certifies; that stays compression_routing's call."""
    assert "compression" not in aux._FAST_MODEL_TASKS
    _provider, model, *_ = _route(monkeypatch, "compression")
    assert model == MAIN


@pytest.mark.parametrize("task", ["title_generation", "goal_judge", "monitor"])
def test_an_explicit_opt_out_pins_a_task_to_the_main_model(monkeypatch, task):
    _provider, model, *_ = _route(monkeypatch, task, config={"prefer_fast_model": False})
    assert model == MAIN


@pytest.mark.parametrize("task", ["title_generation", "goal_judge", "monitor"])
def test_an_explicit_opt_in_keeps_working(monkeypatch, task):
    _provider, model, *_ = _route(monkeypatch, task, config={"prefer_fast_model": True})
    assert model == FAST


def test_every_mapped_class_is_a_row_in_the_table():
    for task, work in model_routing.AUX_TASK_CLASSES.items():
        assert work in model_routing.ROUTES, (task, work)


def test_the_fast_set_is_the_table_s_cheap_rows():
    """monitor and the classify tasks are in; the set is the table's answer, not a hand list."""
    assert "monitor" in aux._FAST_MODEL_TASKS
    assert model_routing.route_for("classify").needs == "cheap"
    assert aux._FAST_MODEL_TASKS is model_routing.CHEAP_AUX_TASKS


def test_the_fast_set_is_the_cheap_rows_minus_compression():
    cheap = {
        task
        for task in model_routing.AUX_TASK_CLASSES
        if model_routing.route_for(model_routing.class_of_aux_task(task)).needs == "cheap"
    }
    assert set(aux._FAST_MODEL_TASKS) == cheap - {"compression"}
    assert "title_generation" in aux._FAST_MODEL_TASKS
