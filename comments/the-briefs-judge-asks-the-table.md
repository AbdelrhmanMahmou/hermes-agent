# The brief's judge asks the table

- commit: (this commit)
- date: 2026-12-21

First caller wired to `agent/model_routing.py`, and the safest one: the brief's judge, which decides
the narrow band of items no rule could settle. It used to ride whatever `call_llm(task="monitor")`
resolved; it now asks the table, as the `classify` row, and passes the model it chose.

**What the row is and what moves.** The judge gathers the side-task models this profile has
configured - `monitor`, `compression`, `title_generation` - as candidates, with their tiers from the
family-name heuristic (`tier_of`: haiku/mini/nano/flash/lite/small/instant are cheap, opus/o3/o4/pro/
ultra are frontier, everything else standard). `classify` needs only the cheap tier, so every
candidate qualifies and the cheapest *priced* one wins. In a profile whose monitor route is a
frontier model and whose compression route is a haiku, the judge now runs on the haiku. In a profile
where nothing is configured, the table has no candidates, the decision names no model, and the call
keeps exactly the route it had - which is the case most installs are in, so most installs see no
change at all.

**Tiers are a name heuristic, on purpose.** A model the table cannot place is `standard`, never
`cheap`, so an unrecognised name can only keep the behaviour it has. The alternative - a curated
tier per model id - is a table that goes stale the week after it is written.

`tests/briefing/test_judge_routing.py` (9 tests): the cheaper side-task model wins, an unpriced
route never beats a priced one, nothing configured keeps the caller's own route, the call actually
carries the chosen model with `task="monitor"` intact, and the family heuristic itself per name.
`tests/briefing` as a whole is 76 green.

## The decision carries the whole route

Follow-up in the same shape: a `Candidate` now carries its endpoint, key and wire mode, `Decision`
carries the chosen `Candidate`, and `Decision.route()` hands a caller the keyword arguments to pass
straight through. The judge uses that - it gathers each side task's route from its own config and
passes `model`, `provider`, `base_url`, `api_key` and `api_mode` together - because a model id sent
to another provider's endpoint is a failed call, not a saving. This is also the shape the summarizer
wiring needs: the aux client resolves a route tuple, not a bare model name.

