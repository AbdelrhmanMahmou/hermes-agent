# gateway: record a prayer answered in the chat

- commit: `62ad5f7d8749649a86ef727dd981efeedb4ce738`
- date: 2026-12-20

`reminders/inbound.py`, called from `_hm_before_turn` before the turn starts: when a recent prayer
follow-up is still unanswered and the inbound message is a short yes or no ("صليت", "ايوه",
"الحمد لله", "yes", "prayed" / "لسه", "not yet"), the answer is recorded from the message itself.
So the answer lands even when the turn that replies to him fails or the model is busy - the store,
not the transcript, is what the next question consults.

It is silent: the turn still runs and answers him normally. It only fires inside an eight-hour
window after the question and only for a message of four words or fewer, so an ordinary sentence
("صليت العصر في الجامع مع أصحابي...") is never taken for an answer. A no is remembered without
recording a prayer, and another speaker's yes never touches this store.

Ran: `pytest tests/reminders/test_reminders_inbound.py` (9 tests: a yes recorded, five ways of
saying yes, a no, a long sentence ignored, an old question, another speaker, no question pending),
plus `tests/gateway/test_exec_quick_command_tree.py` and
`tests/hermes_cli/test_marked_home_quick_commands.py` for the hook path.
