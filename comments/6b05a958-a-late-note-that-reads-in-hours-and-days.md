# reminders: a late note that reads in hours and days

- commit: `6b05a95834116b9023d3e817ea2db731795fc6b3`
- date: 2026-12-20

A reminder found three hours late said "متأخر 180 دقيقة": accurate, and unreadable at a glance.
`reminders/engine.py` now picks the largest unit that still reads naturally - minutes under 90,
hours under 36, then days - in the reminder's own language.

Ran: `pytest tests/reminders/test_reminders_engine.py`, including a new case for 2 hours and 48
hours.
