# reminders: one writer at a time across processes too

- commit: `424bc1fff3e2b3d16fe5bc4607bfc7c92f44a4b2`
- date: 2026-12-20

A gateway and a desktop backend can both tick the same stores, and a reminder that fires twice is
worse than one that fires a minute late. The store now holds a lock file beside the JSON - flock on
Unix, msvcrt on Windows - for the whole read-modify-write, so a second writer waits instead of
racing it.

Ran: `pytest tests/reminders/test_reminders_store.py`. The cross-process test is real: a subprocess
holds the lock for 1.5s and the parent measures that its own write waited.
