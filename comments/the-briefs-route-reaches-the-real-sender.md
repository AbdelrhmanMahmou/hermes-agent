# The brief's route reaches the real sender

- commit: (this commit)
- date: 2026-12-21

The brief landed at `790fc24a` with every test handing `engine.tick` a delivery double, so the one
thing nobody had proven was the seam the gateway actually uses: the route stored when the brief was
set, through `reminders.delivery.deliver`, to the platform sender.

`tests/briefing/test_brief_reaches_the_sender.py` leaves that path in place and patches only
`gateway.outbound.send.send_message_tool` at the bottom. It proves four things in one run: a tick
before his moment sends nothing; the tick at his moment sends exactly one message; that message
goes to `telegram:42`, the target built from the route stored in his file, and is byte-identical to
the text the brief built (which carries the day's entry and its link); and a second tick half an
hour later sends nothing at all.

What it still does not prove: that Telegram accepts the message. That needs his bot token and a
live session, and it is the one step a sandbox cannot own - the same boundary `deploy/health.sh`
describes for the runtime's own delivery check.
