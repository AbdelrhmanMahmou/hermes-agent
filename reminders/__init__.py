"""Reminders: timers and prayer-time nudges, one speaker's own.

A reminder is a record in the speaker's own ``utility`` space (``gateway/user_scope.py``), so it is
read, cancelled and fired only for them. ``tools/reminder_tools.py`` writes the records; the
gateway's reminder tick (``reminders.engine``) fires them into the chat they were set from.
"""
