# reminders: prayer nudges from the speaker's own city and adhan

- commit: `0a71b2132f698a4299b15792f6e9dd0789f6c602`
- date: 2026-12-20

`reminders/prayer.py`: a plan carries the speaker's city, calculation method and zone. The times
come from the existing `tools/prayer_times_tool.py` calculation (already verified against aladhan
for Cairo) - nothing astronomical is reimplemented, and nothing is hard-coded to Cairo: Riyadh gets
Umm al-Qura in Asia/Riyadh and its times differ from Cairo's on the same day.

Each cycle arms a nudge `lead_minutes` before the adhan and a question `follow_up_minutes` after it.
When those fire, the next prayer is armed - a fixed daily cron time would drift off the adhan by a
minute a day, this cannot. A nudge whose moment already passed is skipped (a nudge after the adhan
is noise); the question still asks. The wording is Arabic or English per the plan.

Ran: `pytest tests/reminders/test_reminders_prayer.py` (7 tests: per-city zone/method/times, next
adhan, the pair's offsets, no duplicate arming, a passed nudge skipped).
