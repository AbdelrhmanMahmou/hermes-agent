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

## Tried with the two fixture constants moved, and why it still fails

The overflow point moved 50000 -> 70000 and `threshold_tokens` moved in steps, with no assertion and
no product code touched. Measured:

- overflow 70000, threshold 12000: compression fires at **seven** messages, not from the overflow but
  from the preflight estimate - `~14,403 tokens >= 14,000 threshold` - which is the tools a turn now
  carries. Tail is still `PRESSURE_1..3`.
- threshold 14000 / 14233 / 14460 / 14500: still seven messages. The pre-API check reports
  `~14,643 request tokens` at seven messages, above all of those, so it compresses there.
- threshold 15500: the trigger moves past seven messages, and then **two** summaries are requested -
  the compaction lands later and a second one follows, so the `== 1` assertion fails instead.

The upstream base passes this file through a different trigger: its wire crosses 50000 at the fifth
pressure turn, so it compacts at nine messages with no estimate involved. On the branch the estimate
fires first, at seven. Any single threshold that clears the seven-message estimate also lets a second
compaction through later, so this is not a number to pick: it is a fixture whose trigger and whose
one-compaction expectation were both written against the smaller turn.

Left red. The options are a fixture decision - shrink the per-turn size so the estimate stays under the
trigger for five turns, or let this journey assert one compaction per transcript rather than one
summary request - and both change the scenario, so neither is mine to take.
