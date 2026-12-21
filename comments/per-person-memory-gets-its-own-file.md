# Per-person memory gets its own file

- commit: (this commit)
- date: 2026-12-21

The built-in `memory` tool keeps one `MEMORY.md` and one `USER.md` per profile. That is right for
one user and wrong for a bot that answers many: every person's facts would share one file and one
budget, and one person's note would enter another person's prompt.

`tools/memory_people.py` is the storage half of a per-person surface: `PersonMemory` (load, add,
forget, save) over one file per person under `memories/people/`, with the same `§` delimiter, the
same strict injection screen (`_scan_memory_content`) and the same atomic write as the profile
store, and the char budget counted per person rather than shared. `key_for(platform, chat_id)`
turns a route into a stable, file-name-safe key, so the same person lands in the same file after a
restart and a hostile id cannot walk out of the directory.

What it deliberately does not do yet: the model-facing tool. That is a new core tool, and a new
core tool also means the prompt-surface snapshot and its approval - a separate change with its own
review. Until then this is a library nothing calls, which is exactly what the commit says.

`tests/tools/test_memory_people.py` (8 tests) pins what a restart depends on: two people never see
each other's entries, a fresh instance reads what the previous one wrote, a duplicate is not
written twice, the budget refuses instead of truncating and leaves the file as it was, a poisoned
entry is refused and writes no file at all, `forget` persists, `key_for` is stable and stays inside
the directory, and the default directory is `HERMES_HOME/memories/people`.
