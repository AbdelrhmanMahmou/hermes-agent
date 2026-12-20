# reminders: a message from a passer-by creates no space

- commit: `a12cc39469f8f332544d626aac9f3aaa7b5192dc`
- date: 2026-12-20

The inbound hook resolved the speaker's folder through `guard()`, which creates it. Every ordinary
message from someone with no reminders would have left a directory behind. It now checks the role
allows the utility space, reads the exact path it would write to, and stops when nothing is there.

Ran: `pytest tests/reminders/test_reminders_inbound.py`, including a new case asserting a stranger's
message leaves no directory.
