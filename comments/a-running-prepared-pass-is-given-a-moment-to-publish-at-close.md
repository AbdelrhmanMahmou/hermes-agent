# A running prepared pass is given a bounded moment to publish at close

- commit: (this commit)
- date: 2026-12-21
- file: agent/prepared_compaction.py

`PreparedCompaction.save` (the chat closes, `chat_closed` / `agent_released`) saved a *completed*
summary on the session row and cancelled a *running* pass outright. A pass cancelled at close has
usually already dispatched its summary request - the daemon log for the managed-worker handoff shows
the dispatch and the cancellation 0.04 s apart - so the completion was paid for and the summary thrown
away, and the next agent of the session then summarised the same window itself.

Now `save` waits up to `_CLOSE_WAIT_SECONDS` (5 s) for a running pass of this session to publish, and
saves what it published on the session row for the next agent, exactly as it already did for a
completed one. The wait is bounded and polls `_WAIT_POLL_SECONDS`: past the bound, or if the pass is
cancelled, it returns None and `discard` cancels the pass exactly as before, so a slow or stuck
summary can never hold a shutdown open.

Verified: the five prepared-compaction suites are green (67 passed), and the log for the managed-worker
handoff now reads

    pass started ... origin=turn-end window=1-2
    waiting for the running pass at close ...
    pass completed ... window=1-2 in 0.0s
    saved ... window=1-2 reason=chat closed
    (next agent) restored ... window=1-2

**It does not by itself make `test_worker_compression_admission.py` green.** That fixture forces its
compaction through a provider-proven overflow (the peer answers `context_length_exceeded`), and an
overflow-recovery compaction is `fresh` by design (`fresh=bool(fresh_summary or focus_topic or
bypass_cooldown)`), so the restored summary is refused with `reason=fresh summary required` and the
worker summarises again. One summary in that scenario needs a second decision: whether an overflow
recovery may splice a saved prepared summary whose window still matches.
