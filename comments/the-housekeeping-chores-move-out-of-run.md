# The housekeeping chores move out of run.py

- commit: (this commit)
- date: 2026-12-20

`gateway/run.py` was 12 lines over its cap (4891 > 4879). Five of the chores the housekeeping
thread runs are self-contained - the channel-directory refresh, the misfire catch-up sweep, the
curator tick, the memory trim and the checkpoint prune - so they are now
`gateway/housekeeping_chores.py`, under names without the `_housekeeping_` prefix they no longer
need.

What stayed in run.py: the thread itself and `_housekeeping_chore`, the wrapper that keeps one
failing chore from stopping the loop. That is the loop's own behaviour, and the chores are what the
loop runs.

Three tests patched those functions by name on `gateway.run`; they patch
`gateway.housekeeping_chores` now, which is where the functions are. 11 tests pass in
`tests/gateway/test_housekeeping_idle_collect.py`, `tests/gateway/test_plugin_check_housekeeping.py`
and `tests/hermes_cli/test_plugin_idle_tasks.py`.

`run.py`: 4891 -> 4861 lines against a cap of 4879.
