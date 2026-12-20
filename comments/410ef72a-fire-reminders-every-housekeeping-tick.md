# gateway: fire reminders every housekeeping tick

- commit: `410ef72ab5ab25b41922e73225a8d53ea2af7945`
- date: 2026-12-20

`gateway/run.py`: the housekeeping thread runs the reminder tick. A reminder fires while the
gateway serves; one that came due during downtime fires on the first tick after it starts, marked
late. A failing tick is logged and the next one retries, so a bad store cannot stop the chore.

Ran: `pytest tests/gateway/test_cron_delivery_housekeeping.py` (the housekeeping harness this
chore sits in) and the reminders suite. Not run: a live gateway process - this box has no bot
credentials, so the tick's own wiring is exercised through the engine and the housekeeping tests
rather than a real gateway.
