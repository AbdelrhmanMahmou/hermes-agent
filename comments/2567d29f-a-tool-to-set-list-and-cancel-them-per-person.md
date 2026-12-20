# reminders: a tool to set, list and cancel them, per person

- commit: `2567d29f1cac277691bc8b9380ec4ca3eeeaded5`
- date: 2026-12-20

`tools/reminder_tools.py`, toolset `reminder`: set / list / cancel for a timer,
prayer_set / prayer_off / prayed / status for the prayer cycle.

The speaker is the identity the runtime exported for this turn, and the chat is the one the turn
came from - neither can be named in an argument, and a test passes `platform`/`chat_id`/`route`
anyway to prove the record keeps the real chat. Every record lands in that speaker's own store.
`prayed` records one entry per prayer per day and says when it was already recorded.

The toolset joins `gateway/guest_tier.py`'s utility tier, so a guest gets timers and prayer nudges
and nothing of anyone else's; the prompt-surface snapshot is regenerated for the new core tool
(+503 tool tokens on the stock surface).

Ran: `pytest tests/reminders/test_reminder_tool.py` (11 tests: set/list, isolation between two
speakers, the route argument ignored, a past time refused, prayer arming, prayed recording,
prayer_off, and the whole way through the tool to a fired reminder), plus
`tests/tools/test_toolsets.py`, `tests/tools/test_registry.py`, `tests/gateway/test_guest_tier.py`
and `tests/ci/test_prompt_surface.py`.
