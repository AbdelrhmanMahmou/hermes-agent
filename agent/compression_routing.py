"""The compression route the routing table may hand over, and the lane that certifies it.

``agent.model_routing`` decides which model answers which work. This module is where a compression
route can come from it: the candidates are the profile's own side-task routes, and a route is only
adopted when its config declares an explicit non-reasoning route for that exact provider and model,
so adoption can never hand compression a lane it cannot certify. Nothing certified means no route,
and compression keeps the route it already had.

The auxiliary config lives in ``agent.auxiliary_client``, which imports this module, so the lookups
are imported at call time.
"""

from __future__ import annotations

from typing import Any, Optional

from agent import model_routing

# The side tasks whose routes the table may pick from: each is a real side task with its own
# configured destination, so a route adopted from one is a route the profile already runs.
_SIDE_TASKS = ("monitor", "title_generation")


def routed_route() -> Optional[dict[str, str]]:
    """The cheapest side-task route the table picks for compression, when its lane certifies."""
    from agent.auxiliary_client import _fast_lane_config_fields, _get_auxiliary_task_config

    compression_config = _get_auxiliary_task_config("compression")
    _cfg_provider, cfg_model, _non_reasoning = _fast_lane_config_fields(compression_config)
    if cfg_model and cfg_model.lower() != "auto":
        return None  # compression names its own model; the table does not overrule it
    candidates = []
    for task in _SIDE_TASKS:
        config = _get_auxiliary_task_config(task)
        provider, model, non_reasoning = _fast_lane_config_fields(config)
        if not non_reasoning or provider in {"", "auto"}:
            continue
        if not model or model.lower() == "auto":
            continue
        candidates.append(
            model_routing.Candidate(
                model,
                model_routing.tier_of(model),
                provider=provider,
                base_url=str(config.get("base_url") or "").strip(),
                api_key=str(config.get("api_key") or "").strip(),
                api_mode=str(config.get("api_mode") or "").strip(),
            )
        )
    decision = model_routing.choose("summarize", candidates, price=model_routing.price_of)
    if decision.candidate is None:
        return None
    return {"provider": decision.candidate.provider, "model": decision.candidate.model}


def adopted_route(task: str, resolved_model: Optional[str]) -> Optional[tuple[str, str]]:
    """(provider, model) compression may adopt for this task, or None to keep the current route."""
    if task != "compression" or resolved_model:
        return None
    routed = routed_route()
    if routed is None:
        return None
    return routed["provider"], routed["model"]


def certifies_routed_route(actual_norm: str, actual_model: Optional[str]) -> bool:
    """Whether the route in use is the routed one: normalized provider and model both match."""
    from agent.auxiliary_client import _normalize_aux_provider

    routed = routed_route()
    if routed is None:
        return False
    if actual_norm != _normalize_aux_provider(routed["provider"]):
        return False
    return str(actual_model or "").strip().lower() == routed["model"].lower()


def config_claims_fast_lane(config: dict[str, Any]) -> bool:
    """Whether task config declares fast-only controls that cannot leak."""
    from agent.auxiliary_client import _fast_lane_config_fields

    provider, model, non_reasoning = _fast_lane_config_fields(config)
    return provider not in {"", "auto"} and model.lower() not in {"", "auto"} and non_reasoning
