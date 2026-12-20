# A rule for the handler that swallowed it with no log at all

- commit: (this commit)
- date: 2026-12-20

The loop's first BLE001 rewrite moved a caught exception out of a `%s` and into
`exc_info=True`. It refused the other half of the rule's remedy, and it refused them honestly:
`the handler does not log the exception it caught, so this rule's rewrite has no call to move`.
That is the larger half. Of the ten BLE001 findings left on this tree, eight were that shape.

`TracebackInserted` is the second rewrite for the same rule. It inserts

    logger.debug("<module>.<function> swallowed an exception", exc_info=True)

as the handler's **first** statement - before the fallback runs, so a fallback that itself raises
cannot eat the traceback. A module that logs through no logger is given one, because a handler
cannot log through a name that does not exist: `import logging` goes into the plain-import block
in sorted position and `logger = logging.getLogger(__name__)` below the last import.

`REPAIRS` is now a chain per rule id rather than one repair per rule: the rewrites are tried in
order and the first that changes the file wins, so a message-only log still takes the original
rewrite and only a handler with no log reaches the insert. `_FirstApplied` carries the rule id, so
`loop.run` is unchanged.

What it refuses, with the reason, instead of guessing:

- a body on the `except` line (`except Exception: return {}`) - reflowing that line is a hand edit;
- a module with no plain `import` line to sort `import logging` into;
- a module whose logger is not named `logger` or `log` - the check's own rule reads those names.

The level is `debug`. The boundary exists so the turn does not fail, so the traceback is recorded
without a path that runs on every turn starting to shout; the check accepts any level that carries
`exc_info=True`, and raising it is one word.

Tests: five new cases in `tests/architecture/test_repairs.py` (insert with a logger, insert and
give the module one, refuse inline, refuse no-import, and the chain preferring the rewrite over
the insert). 32 pass across `tests/architecture/{test_repairs,test_loop,test_findings}.py`.
