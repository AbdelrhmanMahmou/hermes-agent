# Left-core recovery moves out of run_startup

- commit: (this commit)
- date: 2026-12-20

The merge put `gateway/run_startup.py` at 2010 lines against a target of 2000: upstream had it at
1998 and our work added the rest. The two `recover_left_core_*` functions are one subject - the
plugins that left core, installed per home at gateway start - so they are
`gateway/startup_recovery.py` now, and `run_startup` re-exports both names so `run_adapters` and
`run_platform_reconcile` keep importing them from where they always did.

2010 -> 1985 lines. Health is measured against the merged upstream base now:
`code health: 218 files vs 89d051cef428: 0 blocking, 0 advisory`.
