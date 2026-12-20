# The waiver goes on the line the check names

- commit: (this commit)
- date: 2026-12-20

`scripts/check_wa.py:108` kept failing BLE001 after it was waived, because the waiver sat on the
line below the finding - on `traceback.print_exc()` - while the check names the `except` line.
A comment on the next line is not a reviewed comment on the line: the health check reads the
line it reports.

The reason is unchanged and still true: the lane prints the traceback and returns 0, which is the
boundary the rule asks for, and a lane that cannot import must not fail a commit it cannot judge.
Health now lists it under "Allowed by comment" instead of "blocking".
