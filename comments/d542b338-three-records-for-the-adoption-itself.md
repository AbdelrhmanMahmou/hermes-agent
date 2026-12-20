# three-records-for-the-adoption-itself

- commit: `d542b3387fb3b4f4af788e9fe2dc1a14b3791477`
- date: 2026-12-20

`docs/decisions/` is created by the framework's own `adr_new.py`, so the numbering and the template are its. Three records: 0001 (adopt whole, vendored, reached through the CLI), 0002 (the gate beside `scripts/check`, in its own commit), 0003 (the runtime approval detector is not replaced, with the 44-command overlap that decides it).

0003 is the one worth keeping: it records that the framework's guard catches 13 of the 44 commands and the repository misses none of them, so the guardian model call stays and the security path is untouched. Two shapes neither detector catches are written down there rather than fixed in this change.
