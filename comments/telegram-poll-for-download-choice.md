# A download choice is a Telegram poll, not a text list

- commit: (this commit)
- date: 2026-12-20

"الليست بالمناسبة تبقى بول مش ليست نص" — he picks with a tap.

`send_poll` on the Telegram adapter sends a real poll: `sendPoll`, not anonymous (an anonymous
poll says nothing about who answered), single answer, and Telegram's limits applied here rather
than being rejected by the API - ten answers, 100 characters each. The poll id is remembered
with its options and the callback, and a `PollAnswer` handler maps the tap back to the value
the caller asked for.

`media_download.poll_options()` builds those answers from the probed menu, keeping the number
in front of each label so a tap resolves to a choice.

22 tests in `tests/tools/test_media_download_tool.py`, two of them for the poll shape.
