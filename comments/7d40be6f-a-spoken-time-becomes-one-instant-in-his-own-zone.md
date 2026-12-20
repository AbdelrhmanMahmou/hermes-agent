# reminders: a spoken time becomes one instant in the speaker's own zone

- commit: `7d40be6f52f3e30c9e1cd70e67bc70dfab5ec476`
- date: 2026-12-20

`reminders/parse.py`: "in 1h30m", "in 45 minutes", "21:30", "9:30pm", "today 17:00",
"tomorrow 08:00" and an ISO timestamp all resolve to one absolute instant, read in the speaker's
IANA zone. A bare clock time already past today means tomorrow, which is what "at 7" means at 9pm.

DST is the point. A wall clock that does not exist that day (the spring-forward gap) moves to the
first minute that does - Cairo's 00:30 on 2026-04-24 becomes 01:30. An hour that happens twice
(the fall-back overlap) takes the first of the two - London's 01:30 on 2026-10-25 stays BST. Both
say so in a note. Because the instant is stored absolutely, a change after the reminder was set
cannot move or drop it; the test sets one the night before the London change and gets 09:00 GMT.

Ran: `pytest tests/reminders/test_reminders_parse.py` (13 tests, incl. both DST cases and the
Cairo gap).
