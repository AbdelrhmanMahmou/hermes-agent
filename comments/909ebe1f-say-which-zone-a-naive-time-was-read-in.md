# reminders: say which zone a naive time was read in

- commit: `909ebe1f56fea5f5dba9471e4c7c3855ed8a0ec3`
- date: 2026-12-20

A guest has no stored zone, so "at 21:30" is read in the profile's zone. The answer now names the
zone it used and invites them to send their own, instead of quietly firing at the wrong local hour.
The owner, whose profile zone it is, hears nothing extra.

Ran: `pytest tests/reminders/test_reminder_tool.py`, including a new case for the guest note.
