---
status: accepted
date: 2026-12-20
decision-makers: [Abdelrahman Mahmoud]
consulted: []
informed: []
supersedes: null
revisit-by: 2027-03-20
---

# 0001. Adopt Well Architected as a vendored framework

## Context and problem statement

A personal agent spends most of its model budget on judgement, and every judgement a rule could
have made is a call that did not need to happen. This repository already answers the runtime half
of that question: `awareness/` settles a message by rule and spends the cheapest configured model
only where two readings are both supported, `briefing/` judges only the band between its floor and
`floor * JUDGE_BAND`, and `approval/detection` decides dangerous commands deterministically. What it
has no answer for is the engineering judgement around a *change*: which constraint a migration,
retry budget, cache or authorization rule has to satisfy, and what proves it does.

Well Architected publishes 143 architecture skills, 63 deterministic checks, a routing CLI and a
decision-record tool for exactly that judgement. The question is not whether the material is good
but how much of it belongs in a repository that already has its own skills, its own gate and its own
prompt budget.

## Decision drivers

- Fewer model calls for the same work, without removing judgement where judgement is the only tool.
- `AGENTS.md`: the core is a narrow waist; capability arrives as a CLI command plus a skill.
- `AGENTS.md`: per-conversation prompt caching is sacred - a larger skill index is a cost on every
  API call of every conversation.
- One task, one owning rule, one deterministic check where a check exists.

## Considered options

1. Vendor the framework whole and reach it through its CLI (`scripts/wa`), loading one skill line
   into the index.
2. Take a trimmed selection of the skills that fit this repository.
3. Do nothing: keep the model as the only source of engineering judgement.

## Decision outcome

Chosen option: **Option 1**, because the owner asked for the framework by name and its value is in
coverage, not in a curated subset; and because vendoring it *inert* costs the prompt nothing while
its CLI is available the moment a task needs it.

### Consequences

- Good: a change can be routed to its owning rule and its checker in two calls
  (`wa check plan`, `wa skills brief`) instead of a search that finds nothing (see
  `docs/wa-cost.md`: the repository's own search answers 0 of 8 change topics, the routing answers 8).
- Good: 63 deterministic checks become available without a line of core code.
- Bad: 18 MB and 1,820 files in the tree, and the CLI needs Node 22+ and one `npm ci` build.
- Bad: the framework's skills overlap this repository's own; a reader must know the repository's
  rules win (`skills/software-development/well-architected/SKILL.md` says so).
- Neutral: updates are a re-copy from a newer tag plus `evals/wa_cost_probe.py`, never a local edit.

### Confidence

Medium. The measurement covers four tasks (`docs/wa-cost.md`); the reminder, briefing and permission
paths show no change, and only the change-routing path moves. Revisit when a release of the
framework changes what its CLI answers, or when `wa check plan` starts returning a skill this
repository's own `skills/` already covers.

### Confirmation

`python evals/wa_cost_probe.py` reports the four tasks' model calls and tokens; `python scripts/wa
gate check --mode scope` runs the framework's checks; `tests/skills/test_authoring_standards.py`
keeps the one skill line inside the prompt budget.

## Pros and cons of the options

### Option 1 - vendor whole, reach it through the CLI

- Good, because the coverage question is answered once instead of per task.
- Good, because nothing is imported by the core, so the prompt surface grows by one index line.
- Bad, because a vendored tree is a maintenance liability and must be re-copied, not patched.

### Option 2 - a trimmed selection

- Good, because the tree stays small and every skill is one this repository would use.
- Bad, because the owner asked for the framework, and a selection re-opens the question of what to
  take on every new task.

### Option 3 - do nothing

- Good, because the repository's own gates stay the only authority.
- Bad, because engineering judgement then costs a model call every time, and the same design
  question is re-argued instead of read.

## Advice received

| Who (role) | Date | Advice | Followed? Why / why not |
|------------|------|--------|-------------------------|
| Owner | 2026-12-20 | Add it and run it; keep the measurement honest | Yes: whole tree vendored, numbers in `docs/wa-cost.md` |

## Related

- Principles: narrow waist, capability at the edges; prompt caching is sacred
- Related ADRs: 0002 (the gate), 0003 (the runtime detector)
- Supporting material: `docs/wa-cost.md`, `vendor/well-architected/VENDORED.md`
