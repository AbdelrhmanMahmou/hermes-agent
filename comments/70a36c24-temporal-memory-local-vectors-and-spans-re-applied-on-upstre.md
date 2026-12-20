# feat(memory): temporal memory, local vectors and spans, re-applied on upstream main

- commit: `70a36c24cf4639e3dbe68e2bb26e4c4bf2aa7bb2`
- date: 2026-12-19

Re-applied onto Nous Research's hermes-agent main (v1.0.6) from the instinct/improvements
branch, which stays untouched as the fallback. This is a port, not a paste: every import
was checked against upstream and every seam re-read.

Kept, because upstream does not have it:
* gateway/memory_files.py - notes with valid_from / valid_to / supersedes, is_current,
  supersede(), history(), current_notes(), and a search that excludes expired facts by
  default. Upstream memory is MEMORY.md + USER.md under character caps with no notion of a
  fact that stopped being true, so this is the piece with no upstream equivalent.
* gateway/memory_ingest.py, memory_consolidate.py (the nightly repair pass, due-gated),
  memory_vectors.py (local hashing embeddings, no model, no network), memory_inbox.py (the
  owner-only inbox the pass drains).
* gateway/tracing.py + gateway/event_log.py - spans for a turn and each tool call, stored as
  events. Upstream ships OTel as a plugin (plugin-catalog/hermes_otel.yaml) rather than
  spans in its own store, so this stays as the built-in path.
* evals/golden_tasks.py - six deterministic checks that run in 38 ms.

Adapted to upstream rather than pasted:
* `from utils import atomic_write_text` -> `from utils.files import atomic_write_text`
  (upstream has no root utils.py);
* a small gateway/state_db.py stands in for the previous branch's gateway/unified_db.py,
  deriving <hermes_home>/state.db, since upstream keeps its store behind persistence;
* agent/tool_executor.py: the tool span now wraps upstream's dispatch
  (_run_with_activity_heartbeat around execute(ref.args)) and records state.facts;
* agent/turn_facade.py: the turn span wraps upstream's run_conversation call, which has one
  extra argument (hold_silence_reply) in this version;
* memory_ingest's sha1 id gets usedforsecurity=False: upstream's ruff forbids a bare sha1, and
  the digest is an id, not a signature. Kept sha1 so ids written by the old branch resolve.

Dropped for now, with reasons:
* run_steps / the resumable-run journal: upstream has agent/subagents/resumable.py.
* mcp_server.py: upstream has agent/transports/hermes_tools_mcp_server.py.
* the reminder parser and its two golden tasks: upstream has reminders as a plugin/catalog
  entry, not a deterministic parser, so there is nothing here to exercise yet.

Verified on this branch: 62 memory tests, 22 tracing/event-log/golden tests, 45 in the last
combined run - all passing; golden set 6/6 in 38 ms; ruff clean on every file touched.
