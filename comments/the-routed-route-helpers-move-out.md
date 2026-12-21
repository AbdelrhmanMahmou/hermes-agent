# The routed-route helpers move out

- commit: (this commit)
- date: 2026-12-21

The compression-routing commit put 46 lines into `agent/auxiliary_client.py`, a file that was already
at its cap on main, and cost `_resolve_task_provider_model` two branches (complexity 19 -> 21 against
a target of 20). Two ratchet findings, one cause.

**Where the code goes.** `agent/compression_routing.py` owns the translation from the table's
decision to a compression route: `routed_route()` gathers the profile's side-task candidates and asks
the table, `adopted_route()` answers for a task, `certifies_routed_route()` says whether the route in
use is the routed one, and `config_claims_fast_lane()` keeps the leak guard's question beside them.
The helpers reach `agent.auxiliary_client` lazily, because that module imports this one at load.

**What the call sites look like now.** Adoption is one unconditional call whose result the caller
returns as a tuple, so the second `if` leaves `_resolve_task_provider_model` and its complexity is
back to 20; certification is one predicate instead of a nested comparison. `auxiliary_client.py` goes
8181 -> 8134, under its 8135 cap.

**What does not change.** Same candidates, same table call, same refusal when nothing certifies, and
the same fallback: no certified route means compression keeps the route it already had.
`tests/agent/test_compression_routing.py` asks `compression_routing.routed_route()` directly; 111
tests across compression routing, prepared compaction and micro-compaction are green.
