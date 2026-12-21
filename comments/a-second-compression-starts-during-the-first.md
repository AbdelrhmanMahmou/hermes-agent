# The duplicate summary is the prepared pass, cancelled after its request was dispatched

- date: 2026-12-21
- status: open, mechanism identified, not a branch regression
- file: tests/gateway/test_worker_compression_admission.py

`test_automatic_worker_rotation_retains_retry_identity_and_fifo` fails 2 of 2 on this branch and
passes on the upstream base, on `sum(model == 'summary') == 1` (actual 2). The same four messages are
summarised twice, 4.2 s apart, identical shape (system 8418, user 50, assistant 5596, user 272 chars),
neither carrying the summary.

**Who requests the second one: `compression.prepare_ahead`, in the resident process, for a chat that
closes before the pass can be used.** The daemon log for one failing run:

    prepared compaction: pass started session=local-7cda... origin=turn-end window=1-2 turns=1
    Compression summary call dispatched: model=original prompt_chars=14,336
    Auxiliary compression: using custom (summary) at http://127.0.0.1:PORT/v1/
    prepared compaction: dropped session=local-7cda... window=1-2 reason=chat closed (pass running)
    prepared compaction: pass cancelled session=local-7cda... after 0.1s (chat_closed)
    ... 4.2 s later, in the worker that took the session over:
    context compression started: session=20261221_002834_... messages=7 tokens=~14,429
    Compression summary call dispatched: model=original prompt_chars=14,336

The order is: turn end starts a prepared pass, the summary request is dispatched (that is the first
`summary` the peer sees), the chat closes for the managed-worker handoff 0.04 s later, the pass is
cancelled and its summary discarded, and the worker then summarises the same window itself. The
prompt tokens are paid twice; only the completion of the cancelled pass is saved.

**It is not a regression from this branch.** The upstream base does the same thing as soon as the
prompt enters the prepare band: with only `threshold_tokens` lowered from 12000 to 9000 on
`/tmp/pristine`, the same file shows `original, original, original, summary, original, original,
summary, original` and fails 2 == 1. The branch reaches the band because a turn carries its tools
(5 schemas, 6354 chars, plus tool guidance: 4765-char system prompt against 2478), which is the same
~2233-token difference recorded in `the-compaction-journey-test-assumes-a-turn-count.md`. Confirmed
causally on the branch: with `compression.prepare_ahead: False` the file is green, one summary.

**What a fix has to decide.** The pass cannot be adopted across the worker handoff today: a *completed*
prepared summary is saved on the session row and restored by the next agent, but a *running* pass is
cancelled at chat close, and the request was already sent. Two candidate fixes, both changing
behaviour beyond this test:

1. At chat close, let a running pass finish (bounded by the aux timeout) and save its summary on the
   session row, so the worker's compaction splices it. Keeps the capability, spends the completion
   tokens that are already owed on a dispatched request.
2. Do not start prepared passes in a process whose session will rotate to a managed worker. Cheaper
   and simpler, but gives up prepared compaction for every managed-worker session, including the
   in-process hygiene compaction that can still use it (`gateway/run_turn_hygiene.py` `hand_over`).

Left open and the test left red: this is a cost bug in prepared compaction, not a fixture mistake, and
choosing between those two is the user's call.
