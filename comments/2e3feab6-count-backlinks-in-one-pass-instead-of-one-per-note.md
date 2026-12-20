# perf(memory): count backlinks in one pass instead of one per note

- commit: `2e3feab67e345929c951d257a82fb5007f3e70f8`
- date: 2026-12-20

Rendering the index asked backlinks() for each note, and backlinks() walks the whole store, so
a store of n notes was read n+1 times. Measured: 661 ms to render an index over 300 notes and
596 ms to write one, and the nightly pass writes one per kind.

The counts now come from a single pass over the store, accumulated into one map. Same output;
300 notes now render in 55 ms and write in 5 ms - the write was dominated by the same walk.

2 tests: notes() is called at most twice while rendering an index of six notes (it was n+1),
and the backlink counts are still right for a pair that links to each other. 23 passed in the
file, 55 across the memory suites, ruff clean.
