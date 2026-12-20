# A buffered text batch survives the SIGTERM

- commit: (this commit)
- date: 2026-12-20

A message that arrives while the gateway is up is not admitted immediately: text events are buffered per
chat and dispatched after a quiet period (`_enqueue_text_event` -> `_pending_text_batches`, flushed by
`_flush_text_batch` after `asyncio.sleep(self._text_batch_delay_for(...))`). Until that flush, the
message exists nowhere else: no admission row, no transcript row.

Every container swap is a SIGTERM, and the stop path is immediate by design
(`gateway/restart_when_idle.py:14`: SIGTERM keeps its immediate-stop meaning). The stop path touched
`_pending_messages` (spooled to disk and replayed on the next start) but never `_pending_text_batches`,
so a message inside its quiet period at swap time was dropped silently: no `unknown` row, no notice,
nothing for boot recovery to find.

**The fix:** `gateway/shutdown_flush.spool_pending_text_batches` runs in `_stop_begin_teardown`, before
the adapters close, and writes every buffered batch event in the overflow payload shape
`recover_pending_to_db` already replays. The next start admits it like any other queued message. A
short write raises instead of returning a smaller count, and the stop path logs that failure at ERROR
rather than swallowing it: the message is either made durable or visibly reported as lost, never
quietly gone.

**Proved with a real stop, not a mock:** `test_a_real_gateway_stop_spools_the_batch_before_the_adapters_close`
drives `runner.stop()` from the shared restart harness with an event still in its quiet period, and
asserts the spool file exists afterwards. With the hook disabled the same test fails on exactly that
assertion:

    assert [] == ['shutdown_text_batch']

Four tests in `tests/gateway/test_text_batch_shutdown_spool.py` (spooled, short-write raises, nothing
buffered writes nothing, real stop).
