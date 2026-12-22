# Repeated work is found by counting

- commit: (this commit)
- date: 2026-12-22

`/learn` authors a skill when someone asks for one (`agent/learn_prompt.py`). Nothing noticed the
work that already repeats, so the asking depended on remembering to ask. This is the detection half,
and it is deterministic: a sequence of tool calls is a string, and counting strings costs nothing, so
the argument for writing a skill arrives before any model is asked to write one.

**What it does.** `tools/skill_candidates.py`: `Step` is one turn (the request, the tools it took in
order); `find_candidates` slides a window of one to three consecutive turns, counts identical tool
sequences, and keeps the ones that ran at least three times. A longer sequence that repeats as often
as a shorter one inside it wins, so the candidate is the whole workflow rather than one step of it.
`Candidate` carries the count, where the runs started, the most recent request that produced it, and
a slug name to start from. `describe` is one line a person can judge.

**What it deliberately is not.** No model call, no skill written, no files touched. A candidate is
the evidence for a skill, not a skill: writing one is `/learn` and `skill_manage`, with the authoring
standards and the security scan that path already has. A pair that alternates counts as a repeated
pair, which is true of the history and is the caller's to weigh - the default bar of three is what
keeps noise out.

**What is not wired yet, stated plainly.** Nothing calls it in the product; the tool that reads a
session's history and reports candidates is the next slice. This commit is the detector and its
tests: 11 in `tests/tools/test_skill_candidates.py`, one per rule above.
