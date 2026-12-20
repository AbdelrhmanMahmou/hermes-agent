# reminders: the receiving end of a decided schedule

- commit: `0d2bc37e25d044776cd86a96fba5d3d797522a7c`
- date: 2026-12-20

The hour question ("is now a moment to reach him?") belongs to the awareness layer. This is the
receiving end of that answer: `reminders/api.py::create_schedule(spec)` stores a fully-formed spec
exactly as written - text, the speaker's own zone, and either one moment (`when`) or a rule
(`repeat`) - in that speaker's own space.

It refuses rather than guesses: an incomplete spec names every missing field at once, a field it
cannot honour is refused rather than ignored, and a schedule is never read in a zone nobody stated.
The same strictness already guards the tool's `set`; this is the programmatic door beside it.

Ran: `pytest tests/reminders/test_reminders_api.py` (9 tests), and by hand with the real store: a
weekdays 18:00 Cairo schedule stored as written, the real tick on the Monday delivering "⏰ راجع درس
النهاردة" and re-arming to the Tuesday, plus both refusals printed.
