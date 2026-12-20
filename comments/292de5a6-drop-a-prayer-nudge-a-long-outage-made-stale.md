# reminders: drop a prayer nudge a long outage made stale

- commit: `292de5a624f2af2af1182f021d166ef8ad4b1030`
- date: 2026-12-20

A prayer nudge found five hours late is not a reminder any more. Prayer records older than the
stale window are marked expired rather than delivered, so a gateway that was off over a prayer does
not replay it hours later. An ordinary timer from the same outage still fires and still says it is
late - that one is what a person asked to be reminded of.

Ran: `pytest tests/reminders/test_reminders_engine.py`, including the stale prayer and the timer
from the same outage side by side.
