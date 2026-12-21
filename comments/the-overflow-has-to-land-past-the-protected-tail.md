# The overflow has to land past the protected tail

- commit: (this commit)
- date: 2026-12-21
- status: open note, no behaviour change

`tests/gateway/test_journey_compress_restart_fifo.py` is red on this branch, and it is not a
constant. Measured on the fixture (Python 3.14, the test's own loopback model), with the preflight
estimate that charges the turn's own tools as well as its text:

    msgs=5  tokens=8172   threshold=12000
    msgs=7  tokens=10840
    msgs=9  tokens=13508
    pass0: msgs 9->9, tokens 13508->12189
    pass1: msgs 9->9, tokens 12189->12189   (no progress, blocked)

The fixed overhead is ~2.8K tokens (system prompt plus the session's tools); each pressure exchange
costs ~2.2K-3.5K depending on its reply pad. Two separate things follow.

**1. An in-place pass cannot absorb a user turn it has fully replaced.** The preflight pass that
runs when the transcript only just crosses the threshold is the in-place one: it rewrites assistant
and tool content into a marker and keeps every user turn, so the message count does not move
(9 -> 9) and the estimate barely falls (13508 -> 12189). The next pass then makes no progress
(12189 -> 12189) and the turn is blocked. A user turn whose content is fully represented in the
summary still reaches the model verbatim. That is the behaviour worth deciding on: either the
in-place pass may absorb a user turn it has replaced, or it must not claim the pass succeeded.

**2. The fixture cannot ask for both a big overshoot and a single summary.** `protect_last_n`
protects the last two *exchanges*, and the overshoot at the moment of compression is bounded by the
size of the exchange that just arrived - the one sitting in the protected tail. Sizing the fixture
so the estimate lands 30-40% over the threshold therefore always puts the big exchange inside the
protected range, the first pass cannot reclaim it, and a second pass runs (so "exactly one summary"
fails). A uniform exchange size keeps it to one pass but lands it only just over the threshold,
where the in-place path is the one that runs and `PRESSURE_1` stays in the wire.

Measured, both restart modes, on this branch: uniform 700/610/500/436 and non-uniform
(357 + 1292 on the fourth exchange, 330 + 825 on the fifth) all end red, at one of those two
assertions. The engine was not changed.
