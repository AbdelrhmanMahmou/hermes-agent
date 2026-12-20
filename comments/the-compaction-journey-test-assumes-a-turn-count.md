# The compaction journey test assumes a turn count that no longer holds

- commit: (this commit)
- date: 2026-12-21
- status: open, left red

`tests/gateway/test_journey_compress_restart_fifo.py` fails 2 of 2 parameters on this branch and
passes on the upstream base (`ca270f84`). It is not a product bug and not a regression from the branch:
the test assumes a fixed number of turns before the first compression, and a turn now carries its
tools, so the same session reaches the threshold earlier.

**Measured, same test, same config, first turn of the journey:**

| | branch | upstream base |
| --- | --- | --- |
| system prompt | 4765 chars | 2478 chars |
| tools on the turn | **5 tools / 6354 chars** | **0 tools** |
| preflight tokens, 5 messages | 10547 | 8320 |
| preflight tokens, 7 messages | **14403 -> compresses** | 11943 |
| preflight tokens, 9 messages | - | **15566 -> compresses** |

The estimator itself is identical (`estimate_messages_tokens_rough` returns 3383 for the same input on
both trees, 3933 with a system prompt), and every `estimate_request_tokens_rough` call site is
unchanged. The extra ~2233 tokens are the tool schemas plus the tool-use guidance the prompt gains
when the turn has tools - which is the correct state for a turn the gate admitted, and is paid on
every turn by design.

**What breaks:** at 7 messages the journey is `P0, A0, P1, A1, P2, A2, P3`. The head protects `P0`
(`protect_first_n: 1`), and the token-budget tail covers `P1..P3` because each of their replies is
~12600 chars, so the only message left to summarise is `A0`. The test asserts that `PRESSURE_1` is
gone from the wire, and on this branch no user turn is inside the summarised middle at the first
compression.

**What would prove it properly:** the scenario needs the summarised middle to contain user turns
before the first compression. That means the peer's "compression published" signal (which stops the
submit loop as soon as a wire carries the summary) has to fire on a *later* boundary - for instance
after the session has more turns than the protected head and tail can cover - or the journey has to
start from a pre-seeded transcript that already has a middle. Both change how the scenario is driven,
not what it asserts, and neither is a threshold tweak.

The three properties the test exists for are unchanged and still worth proving: the summary is
retained, the summarised turns do not come back verbatim, and the followers are delivered exactly
once, in order, across both a graceful and a crash restart.

Left red on purpose: a rewritten assertion that derived the boundary from the wire was tried and
fails with `no turn was summarised: [0, 1, 2, 3]` - the honest result of the scenario above - so the
test is unchanged rather than weakened.
