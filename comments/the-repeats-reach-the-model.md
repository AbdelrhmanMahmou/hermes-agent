# The repeats reach the model

- commit: (this commit)
- date: 2026-12-22

The detector (373d8af11) counted repeated work but nothing fed it. This is the wiring: a tool the
model can call, on the default surface, that reads the stored transcripts and reports what repeats.

**What it reads.** `tools/skill_candidates_tool.py` turns a session's rows into one `Step` per user
turn - the request, and the tool calls that turn made - using the same transcript reader
`session_search` uses (`persistence.messages.read_transcript`). It reads the ten most recent sessions
the person drove themselves (subagent, cron and tool sessions are excluded: they are not the user's
own work) and hands the steps to `find_candidates`.

**What it says.** One entry per candidate: the tools in order, how often the sequence ran, the request
that last produced it, a slug name, and a `why` sentence - "ran 4 times; the last one was asked as
..." - so the person can decide without reading the transcript. It names `/learn` and `skill_manage`
as the next step, because writing the skill is theirs and stays on the path with the authoring
standards and the security scan. This tool writes nothing, changes nothing, and calls no model.

**Wiring.** Registered in `tools/registry.py`, given its own toolset in `tools/toolsets.py`, and put
in `_HERMES_CORE_TOOLS` so it is actually reachable instead of opt-in. That moves the prompt surface,
so the snapshot is regenerated in this commit, and `tools-reference.md` gains the matching row.

**Costs and limits, stated.** A transcript read is capped at 400 messages per session, the store
browse is bounded at three seconds, and a store that is missing or locked comes back as an error
message, not a traceback. Tests: 8 for the tool, 11 for the detector.
