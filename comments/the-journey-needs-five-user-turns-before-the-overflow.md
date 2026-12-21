# The journey needs five user turns before the overflow, not four

- date: 2026-12-21
- status: open, blocked on a fixture constant
- file: tests/gateway/test_journey_compress_restart_fifo.py

Tried the pre-seeded route for the third property and measured why it cannot work as the fixture
stands. The assertion is `'SUMMARY_RETAINED_FACTS' in wire and not any(t.startswith('PRESSURE_1 '))`,
so `PRESSURE_1` has to be inside the summarised middle at the moment of compression.

**The tail rule decides it.** The window keeps the last three user turns verbatim (`min_tail_user_messages`).
With four user turns at compression - which is what this fixture reaches, because the stub answers
`context_length_exceeded` once the wire passes 50 000 chars, and each pressure turn adds ~14 300 - the
tail is `PRESSURE_1, PRESSURE_2, PRESSURE_3` and the middle is `A0` alone. That is the branch red.
Five user turns would put `PRESSURE_1` in the middle, and that is what the upstream base reached before
a turn carried its tools.

Measured attempts, each reverted:

- six small turns seeded before the pressure loop: compression at 19 messages, tail still
  `PRESSURE_1..3`, and the post-compaction transcript is 12 552 tokens against a 12 000 trigger, so a
  second compaction summarises again (2 summaries);
- four small turns seeded after the second pressure turn, threshold 12 000: same two compactions;
- the same with the threshold at 14 000: one compaction, but the tail is still `PRESSURE_1..3`;
- smaller pressure replies (700 -> 250 `historical detail`): the transcript sits in the prepare band
  longer and three summaries are requested.

The trigger is 85 tokens above the post-compaction transcript in the unseeded journey (11 915 against
12 000), so any real middle pushes it over and the compaction runs twice.

Two constants decide the message count at compression, and both are fixture values rather than
assertions: the stub's 50 000-char overflow point and the per-turn reply size. Raising the overflow
point (or shrinking the reply) to reach five user turns is the only way to keep the assertion as
written, and that is exactly the kind of tuning that was ruled out. The alternative is to change the
assertion, which is also out. Left red, untouched, for that decision.
