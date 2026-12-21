# The journey pins what the overflow owes, not how many passes it takes

- commit: (this commit)
- date: 2026-12-21

`tests/gateway/test_journey_compress_restart_fifo.py` is green, both restart modes, and the way it
got there is a decision, stated here so nobody later reads it as a fix that hid a bug.

**The assertion was relaxed on purpose.** It used to require exactly one summary request per
overflow. That was the shape of the old fixture, not a rule worth keeping: when a first pass does not
reclaim enough, compaction must continue until the transcript fits - stopping at one pass is what
leaves it over budget, which is the failure that actually matters. The count is no longer pinned.
What is pinned instead is everything the journey is about: the overflow resolved (the follower wire
fits the window the fixture's model enforces), `PRESSURE_1` is not on the wire verbatim, the
protected head (`PRESSURE_0`) and the tail (the follower batch) are intact, the compacted turn is
never replayed, the followers run once in order, and every summary request is a real pass over the
transcript (`TURNS TO SUMMARIZE` or `PREVIOUS SUMMARY`) rather than a stray call.

**The fixture's shape changed too, and that is what made the assertions reachable.** Weight spread
evenly over the exchanges overflows on the turn where the big exchange has just arrived, and
`protect_last_n` keeps the newest two exchanges - so the exchange that pushed it over is inside the
protected tail and nothing outside it can be reclaimed. The weight now sits in the second exchange
and the newest exchanges are sized so the overflow lands two turns later, when the heavy exchange is
in the reclaimable middle. `PRESSURE_1` is then summarised legitimately, and the protected head and
tail keep theirs.

Measured on the way here, all on this fixture: uniform 700/610/500/436 (PRESSURE_1 on the wire, or
the in-place pass at 436), bulk on the fourth (1292) and fifth (825) exchange (two summaries, count
assertion), bulk on the second with the newest at 300 (the overflow landed one turn after the bulk,
so the bulk was in the tail again). The shape that holds is bulk 766 on the second exchange with the
newest at 220.
