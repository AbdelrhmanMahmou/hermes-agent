# fix(memory): a fact he says again after it expired is true again

- commit: `64aa16dae4996231a5772d3bc1c8a58cf329c2f3`
- date: 2026-12-19

Found by re-reading apply() against the validity work it now feeds: a quote already present
in a note was skipped as "already recorded". That was right when a note never expired. Now
that notes do, the same sentence said again months later hit the skip and vanished - the
owner restating a fact is exactly how a superseded fact comes back, and the pass dropped it
silently.

apply() now checks whether the note carrying that quote is still current. If it is, the skip
stands (a re-import must not duplicate). If it is not, the note is revived through
supersede(): the old text and the reason it went away stay in the chain, and the new interval
is current again. The report gains a `revived` list so a caller can see it happened.

2 tests: a restated fact is current again afterwards (whichever id the wording lands on), and
the exact same sentence revives its own note with a three-link chain whose newest link is
current. 24 passed across ingest/consolidation, 62 across the memory suites, ruff clean.
