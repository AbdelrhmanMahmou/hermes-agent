# Compression takes the table's route, but only when its lane certifies

- commit: (this commit)
- date: 2026-12-21

Second caller wired to `agent/model_routing.py`, and the one with a contract attached: compression
already has a fast-lane rule, `resolve_compression_fast_lane`, which certifies explicit non-reasoning
controls only for the exact provider and model they were written for, and strips reasoning from the
body when the route cannot carry it. Routing a model in without that contract is how a summarizer
starts burning reasoning tokens or failing the request.

**What it does.** When `auxiliary.compression` names no model of its own, `_routed_compression_route`
offers the profile's other side-task routes - `monitor`, `title_generation` - to the table's
`summarize` row, and adopts the cheapest one. A candidate is offered **only when its own config
declares an explicit non-reasoning route for that exact provider and model**, so adoption can never
hand compression a lane it cannot certify. `_resolve_task_provider_model` returns that provider and
model together, and `resolve_compression_fast_lane` certifies the lane when the actual route is the
one the table picked.

**The fallback is the old route, on purpose.** If nothing certifies, `_routed_compression_route`
returns None, no route is adopted, and compression resolves exactly as it did before - auto-
resolution, or its own configured route. A lane that cannot be certified never sends the request;
it keeps the behaviour that already worked.

**What moves, stated plainly.** A profile whose `monitor` route is a certified non-reasoning haiku
and whose compression names nothing now compresses on that haiku. A profile where compression names
its own model keeps it: the table does not overrule an explicit route. A profile with no certified
side-task route sees no change at all, which is most installs.

`tests/agent/test_compression_routing.py` (6 tests): a certified cheaper route is adopted, an
uncertified one never is, an explicit compression route is not overruled, the lane certifies the
picked route, the lane refuses a route it did not pick, and no certified candidate means no routing
at all. The aux client's own fast-lane and compression tests stay green (4 + 17).
