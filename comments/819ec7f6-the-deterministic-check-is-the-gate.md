# check: the deterministic check is the gate

- commit: `819ec7f6`
- date: 2026-12-20

The framework shipped 63 checks and nothing ran them on a change. A check that a person has to remember to run is a check that runs when the person already suspects something, which is the wrong half of the time.

The lane judges what a commit touches, through the hooks that already exist, so the check decides and the commit waits. The one table is the whole mapping, and the two exceptions are written down where the table is: added files only for the scanner that reports pre-existing findings, and a pass with a message when the CLI has not been built.

Measured on a real defect: a migration that adds a column and an index without `lock_timeout` or `CONCURRENTLY` fails the lane with both findings named and the commit stops.
