# A download choice is a Telegram poll, not a text list

- commit: (this commit)
- date: 2026-12-20

He answers "which one" with a tap. `send_poll` on the Telegram adapter sends a real poll
(`sendPoll`, not anonymous, single answer, Telegram's own limits applied: ten answers, 100
characters each), remembers the poll id with its options, and a `PollAnswer` handler maps the
tap back to the option the caller asked for.

`media_download.poll_options()` turns the probed menu into those answers, with the number kept
in front of each label so the tap maps back to a choice.

The adapter tests and the poll-option tests live with the tool: 22 tests in
`tests/tools/test_media_download_tool.py`, two of them for the poll shape.
