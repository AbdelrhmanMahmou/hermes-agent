"""The one place a model is allowed in, and only for what no rule can settle.

The filter settles everything it can: an item either clears its source's floor or it does not. What
is left is the narrow band just under the floor, where a rule has no opinion and a person would
say "that one, yes". Only the sources that declare ``judge`` send anything here, only their band
does, and the whole band goes in one call to the cheapest configured side-task model. A call that
fails, times out or answers with nothing usable keeps nothing: an unjudged item is not sent, so a
broken model costs a quiet line, never a wrong brief.
"""

from __future__ import annotations

import json
import logging
from typing import Callable, Optional

logger = logging.getLogger(__name__)

MAX_ITEMS = 24
MAX_TOKENS = 320
PROMPT = """You decide what is worth one person's attention in a short daily brief.
They asked to be told about: {criteria}
Below are items no rule could settle. Keep only what this person would be glad to see; drop the
rest. Answer with JSON only: [{{"i": 0, "keep": true}}, ...] and nothing else.

{items}"""


def _prompt(items, criteria: str) -> str:
    lines = [
        f"[{index}] ({item.source}) {item.title}" for index, item in enumerate(items)
    ]
    return PROMPT.format(
        criteria=criteria or "what they asked for, nothing more", items="\n".join(lines)
    )


def _parse(content: str, count: int) -> set[int]:
    text = (content or "").strip().strip("`")
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        return set()
    try:
        rows = json.loads(text[start : end + 1])
    except ValueError:
        return set()
    keep: set[int] = set()
    for row in rows if isinstance(rows, list) else []:
        if (
            isinstance(row, dict)
            and row.get("keep")
            and isinstance(row.get("i"), int)
            and 0 <= row["i"] < count
        ):
            keep.add(row["i"])
    return keep


def _model_for_judging() -> Optional[str]:
    """The cheapest capable model among the side-task models this profile has configured.

    Routing lives in ``agent.model_routing``; this only gathers the candidates a brief may use - the
    side tasks it could ride on - and lets the table pick. Nothing configured means no opinion, and
    the call keeps whatever ``call_llm`` would have chosen for the task.
    """
    from agent.auxiliary_client import _get_auxiliary_task_config
    from agent.model_routing import Candidate, choose, tier_of

    candidates: list = []
    for task in ("monitor", "compression", "title_generation"):
        config = _get_auxiliary_task_config(task)
        model = str(config.get("model") or "").strip()
        if (
            model
            and model.lower() != "auto"
            and model not in [c.model for c in candidates]
        ):
            candidates.append(
                Candidate(
                    model, tier_of(model), str(config.get("provider") or "").strip()
                )
            )
    decision = choose("classify", candidates)
    if decision.model is None:
        logger.info("brief: judging keeps its configured route (%s)", decision.reason)
    return decision.model


def _cheap_call(messages, max_tokens: int, temperature: float):
    from agent.auxiliary_client import call_llm

    return call_llm(
        task="monitor",
        model=_model_for_judging(),
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
    )


def ask(
    items,
    *,
    criteria: str = "",
    call: Optional[Callable] = None,
) -> tuple[set[str], bool]:
    """``(keys worth sending, whether the judgement ran)`` for the items in the band."""
    items = list(items)[:MAX_ITEMS]
    if not items:
        return set(), False
    messages = [{"role": "user", "content": _prompt(items, criteria)}]
    try:
        response = (call or _cheap_call)(messages, MAX_TOKENS, 0)
        content = response.choices[0].message.content
    except (
        Exception
    ):  # a judgement that cannot run keeps nothing; the brief still goes out
        logger.warning(
            "brief: judgement call failed; keeping only what the rules settled",
            exc_info=True,
        )
        return set(), False
    if not isinstance(content, str):
        content = str(content or "")
    keep = _parse(content, len(items))
    return {items[index].key for index in keep}, True
