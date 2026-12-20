# fix(memory): a failed ingest keeps his words instead of dropping them

- commit: `fc641ceb6d0afbc19f3d3252a50dd203457dd595`
- date: 2026-12-19

The nightly pass drained the inbox first and wrote notes second. drain() unlinked the file as
it read it, so anything that made the write fail - a bad note id, a full disk, an exception in
apply() - lost every message in that batch, and the RuntimeError escaped run() and aborted the
repairs as well. Losing what he said because the writing failed is the worst possible trade in
a memory layer.

drain() now takes delete=False for callers that must not lose a message, and a new clear()
empties the inbox once the notes exist. The pass reads, writes, then clears; a failure keeps
the inbox for the next run (apply() is idempotent, so nothing doubles) and is caught there
rather than aborting the repairs below it. The report's ingested list now includes revived
facts as well as new ones.

1 test: a failing apply leaves the message in the inbox. 28 passed across inbox/consolidation,
70 across the memory suites, golden set 6/6. ruff clean.
