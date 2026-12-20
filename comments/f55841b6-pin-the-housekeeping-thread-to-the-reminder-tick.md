# gateway: pin the housekeeping thread to the reminder tick

- commit: `f55841b6183307508da1dba1d8b50d9ce6caa49f`
- date: 2026-12-20

Two tests for the wiring, not for the engine: the housekeeping loop calls the reminder tick, and a
tick that raises is logged instead of escaping into the chore.

Ran: `pytest tests/gateway/test_reminder_housekeeping_tick.py`.
