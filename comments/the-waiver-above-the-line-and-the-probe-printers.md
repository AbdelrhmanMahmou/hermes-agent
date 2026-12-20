# The waiver above the line, and the probe's printers

- commit: (this commit)
- date: 2026-12-20

Three findings, two of them the same mistake in different places.

**HX002 at `architecture/route.py` and `gateway/guest_tier.py`.** The route.py waiver existed and
was correct, but it sat as a trailing comment on the closing `)` two lines below the finding. The
check allows a waiver on the finding's own line or on a comment-only line directly above it, and
nothing else, so the finding stayed. It is now the line above `os.environ.get(...)`. guest_tier.py
had no waiver: the owner handle is read from `HERMES_OWNER_ID` the way the door reads it, which is
the reason `gateway/user_scope.py:77` already carries for the same read, so it carries the same
one rather than a new judgement.

**HX011 at `evals/wa_cost_probe.py`.** `main` was an if/elif ladder over `result["task"]` with four
branches, each printing its own lines. The branches are now `_print_reminder`, `_print_briefing`,
`_print_permission` and `_print_code_change`, and `_PRINTERS` maps the task to its printer, so a
new probe is one row and one function instead of another `elif`.

Health on this tree: **9 blocking -> 6 blocking, 2 advisory**.
