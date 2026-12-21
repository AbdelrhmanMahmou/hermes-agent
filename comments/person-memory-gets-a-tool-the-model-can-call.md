# Person memory gets a tool the model can call

- commit: (this commit)
- date: 2026-12-21

`tools/memory_people.py` landed as a store nothing called. This is the surface on top of it:
`person_memory` with three actions - `add`, `forget`, `list` - keyed by the sender the gateway
resolved for the turn (`scope_from_env().identity`), never by a name the model supplies. A turn
cannot read or write someone else's memory because it never names who it is.

The schema says what the tool is for, in the terms the model needs: the person's own facts, not the
agent's notes; a duplicate is not written twice; an entry that would break their budget is refused
instead of truncating what is there.

**The prompt surface.** A new core tool changes `tools[]` on every request, so the snapshot is
regenerated in this commit (`scripts/ci/prompt_surface.py render`), and `tests/ci/test_prompt_surface.py`
is green (5/5). Two things came with that regeneration and are called out rather than hidden:
`tool_tokens` rises by 187 on each surface, and `tools/reminder.json` picks up a description change
from an earlier commit that was never re-rendered. Two `.rej` files were committed by a previous
failed patch and were the reason the snapshot test could not pass at all; they are deleted here.

**What is not done, and why.** Merging this needs a `hermes-agent-core` approval for the snapshot,
which this run cannot obtain - it is a maintainer approval on the repository, not a local step. The
snapshot is therefore correct but unapproved, and the commit says so. Nothing else about the tool
depends on that approval.
