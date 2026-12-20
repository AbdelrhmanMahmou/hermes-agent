# reminders: a tick that fires them, and says when it is late

- commit: `45434db6e0afcbf2203919908532c40b6e5495f2`
- date: 2026-12-20

`reminders/engine.py` and `reminders/delivery.py`. The tick walks every identity's store under the
users root, delivers what has come due into the chat the reminder was set from, and re-arms the next
prayer pair. It holds the same lock a tool call holds, so a reminder set mid-pass is never lost.

A reminder that came due while the bot was off fires on the first tick after it returns, with a
late notice in its own language ("متأخر 180 دقيقة" / "late by 20 min") - the one thing a person who
asked to be reminded cannot check for themselves. A failed delivery stays pending and is retried,
then parked after five attempts. A prayer question is skipped when that prayer is already recorded
for the day.

Delivery is the gateway's own outbound path: the live adapter for a messaging chat
(`gateway/outbound/send.py`), the local-chat admission for a desktop one.

Ran: `pytest tests/reminders/test_reminders_engine.py tests/reminders/test_reminders_prayer_cycle.py`
(10 tests). One of them is the real thing: a thread running `engine.start`, a real store, a timer
two seconds out - it fires. Also ran it by hand outside pytest: tool -> store -> thread -> delivery
-> `whatsapp:201227269960`, message "⏰ اسقي الزرع".
