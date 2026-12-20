# reminders: each speaker's own store, written atomically

- commit: `9e747db6778a38870fa99eca58a63b7e384d5cd9`
- date: 2026-12-20

`reminders/store.py`: one `reminders.json` per identity, under that identity's own `utility` folder
from `gateway/user_scope.py` - the isolation the shared branch already defines. A guest's reminders
are listed, cancelled and fired only for them; a blocked identity has no store at all (the scope
refuses it).

Writes go through a temp file, fsync, `os.replace` and 0600, so a crash cannot leave a half store.
A per-path lock keeps a tool call and the tick off each other. An unreadable file reads as empty
rather than resurrecting part of a store.

Ran: `pytest tests/reminders/test_reminders_store.py` (7 tests, incl. two identities never seeing
each other's records and a half-written file).
