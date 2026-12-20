# The Telegram handlers that swallow

- commit: (this commit)
- date: 2026-12-20

`plugins/platforms/telegram/adapter.py` had five handlers `error-contract` reports as empty
catches, and they were the reason the loop could not commit a BLE001 fix in the same file. Each one
was read, and they are two different things:

**Deliberate, and now say so with the check's own marker.** `except asyncio.CancelledError: pass`
in `_consume_abandoned_task` - a cancelled task has no exception to observe. `except ImportError`
in the network-error classifier - without telegram's own error types the check falls through to
`OSError`, which is the point. `except UnicodeDecodeError` while caching a document - the file is
binary and the agent already has its path.

**Not deliberate: they now log the traceback.** Scheduling the orphan close, and measuring the
updater-stop deadline, both caught everything and said nothing. Both log at debug with
`exc_info=True`, which is the rule's own remedy, and neither changes what the turn does.

`error-contract`: 5 findings -> 0, 3 allowed. Ruff clean.
