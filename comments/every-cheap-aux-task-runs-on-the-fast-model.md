# Every cheap auxiliary task runs on the fast model

- commit: (this commit)
- date: 2026-12-22

`agent/model_routing.py` already said which classes of work are cheap. The auxiliary path did not
ask it. `_FAST_MODEL_TASKS` was a hand-written set holding one task, `title_generation`, and even
that one only moved off the main model when the profile set `auxiliary.title_generation.
prefer_fast_model: true`. Every other auxiliary call - the monitor, the goal judge, triage, the
approval classifier, presence checks, the group router, the reply register, the profile describer -
went to the main model, which is the most expensive thing on the box, for work the table classes as
cheap.

**What decides now.** `AUX_TASK_CLASSES` maps each auxiliary task to a class of work in the table, and
`CHEAP_AUX_TASKS` is derived from it: every task whose row needs the cheap tier. `_FAST_MODEL_TASKS`
is that set, and `_task_prefers_fast_model` asks `model_routing.aux_task_runs_cheap`, so a task's row
and its routing cannot drift apart. The step that changes is `_main_route_target` - step 1 of the
auxiliary route resolution, the one that otherwise hands the call the main model - which now takes the
provider's auxiliary model for those tasks.

**Three things that do not change.** A task with no row in the table keeps the main model: an
unrecognised name can never be quietly cheapened, and vision, curator and background review are not
in the map. An explicit `auxiliary.<task>.model` still wins before any of this runs. And
`auxiliary.<task>.prefer_fast_model` overrides either way, which is how a profile pins a task back to
its main model without editing the table.

**Compression is deliberately not in the set.** It adopts a route only when its lane certifies it
(`agent/compression_routing.py`, and the certification is why). A cheap model whose lane cannot
certify its non-reasoning controls would cost more than it saves, so compression keeps the main model
unless a certified route is adopted.

`tests/agent/test_aux_task_routing.py`: one test per cheap task that `_main_route_target` actually
returns the provider's fast model, one per task without a cheap row that it keeps the main model, plus
the opt-out, the opt-in and the table-consistency checks. 23 tests.
