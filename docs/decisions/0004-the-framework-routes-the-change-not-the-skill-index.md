---
status: accepted
date: 2026-12-20
decision-makers: [Abdelrahman Mahmoud]
consulted: []
informed: []
supersedes: null
revisit-by: 2027-03-20
---

# 0004. The framework routes the change; it is not a skill the agent may load

## Context and problem statement

The first integration put Well Architected in the repository as a vendored tree, a skill, a gate
configuration and a decision record, and measured it on one question: how many model calls a single
code change costs to find the rule it must follow. On that slice the framework saved one call of
three and doubled the tokens, and the command guard was dropped because the same slice showed it
caught nothing the repository's own detector missed.

That measured the wrong unit. A framework that shapes architecture pays out over a build - every
unit of work that would otherwise be re-derived from the model's own knowledge, and every defect
that would otherwise be found by reading code instead of by a rule. Measured on one question, a
framework looks like a library. Measured on a build, it looks like a route.

## Decision drivers

- The framework was asked for by name: it goes in whole, its CLI and checks run, its decisions live
  in the repository.
- `AGENTS.md`: the core is a narrow waist; capability arrives as a CLI command plus a skill, and
  every tool in the core is sent on every API call.
- `AGENTS.md`: per-conversation prompt caching is sacred - nothing here may touch the system prompt
  mid-conversation.
- Fewer model calls for the same work, where the saving is real and where it is not.

## Considered options

1. **The framework as a skill.** The agent decides whether to load it. Keeps the prompt small, but
   makes the route optional: a model that does not think to look has no rule, which is the failure
   the framework exists to prevent.
2. **The framework as a core tool.** Every call pays for it, and it breaks the narrow-waist rule.
3. **The framework as a deterministic step on the turn's path.** The router runs before the model
   is asked anything, costs no call, rides the user message as a note, and the checks run on the
   change path as a lane of `scripts/check`.

## Decision

Option 3. `architecture/` holds the reading (`task`), the router and brief (`route`), the note, the
check table (`check_map`), the plan and the gate; `gateway/architecture_turn.py` runs it at the turn
seam beside `awareness/`; `scripts/check_wa.py` runs the check table as the `wa` lane.

Two consequences follow, and both are accepted deliberately:

- **A note costs tokens on the turns that route.** ~1.2k tokens of brief on a turn that changes
  code, and nothing on a turn that does not. That is the price of the rule being in front of the
  model, and it replaces two exploration calls.
- **The framework can fail silently.** Every step returns None on failure and the turn runs as it
  would have. A change must never go unstarted because a rule could not be read.

The measurement that justifies it is `evals/wa_project_bench.py`: one service built twice, calls,
tokens, defects caught and tests run in both arms.

## Consequences

- The unguarded build is not slower by one call; it is slower by the exploration and review of every
  unit, and it ships the defects no check judged. The measured multiple is in `docs/wa-cost.md`.
- A repository whose changes never turn on an architecture decision pays the routing read and
  nothing else.
- The `wa` lane must not fail a commit when the vendored CLI is unbuilt; it says so and passes. The
  alternative - building a Node package inside a commit hook - costs more than the lane is worth.

## Links

- ADR 0001 (vendored framework), ADR 0002 (the gate beside `scripts/check`), ADR 0003 (the runtime
  detector is not replaced).
- `docs/wa-integration.md`, `evals/wa_project_bench.py`, `evals/wa_cost_probe.py`.
