---
status: accepted
date: 2026-12-20
decision-makers: [Abdelrahman Mahmoud]
consulted: []
informed: []
supersedes: null
revisit-by: 2027-06-20
---

# 0005. The loop closes without a person in it

## Context and problem statement

The framework puts a rule in front of a change and a check behind it, and `scripts/check` blocks a
commit that breaks one. Everything between those two points is still a person: reading the finding,
deciding it matters, remembering the remedy, running the check again, and remembering to commit.
That is the part that gets dropped on a busy day, and it is entirely mechanical once the repository
has written the rule down.

## Decision drivers

- A finding the repository already flags should not need a person to close it.
- The rule is the authority. A model re-deriving the remedy on every finding is a cost with no
  decision in it.
- An unattended loop must never leave a plausible-but-wrong state behind. Stopping with evidence
  beats guessing.

## Considered options

1. Leave it to the model: give the finding and the brief to a model, let it write the fix.
2. A loop with deterministic repairs, one per rule, and a check after every attempt.
3. No loop; improve the reports so a person closes findings faster.

## Decision outcome

Chosen option: **Option 2**. `architecture/loop.py` takes one finding from the lane, routes it to
the owning skill, applies the rewrite that rule prescribes, re-runs the check and the gate, and
ends in exactly one of three states: green (and committed), escalated with the check's own output
and one yes/no question, or refused because the finding does not say enough to act on.

Consequences:

- A rule with no rewrite is refused, so the loop's reach is exactly the set of rules the repository
  has written a remedy for. That set grows one table entry at a time, each with its own test.
- The loop never spends a model call, so it is cheap enough to run on every finding and cannot
  invent a fix no rule asked for.
- The judge counts every blocking finding on the file, so a repair that trades one violation for
  another is escalated instead of committed.
- The gate is the last word: a gate that did not run is not green, and nothing commits without it.
- Pushing, deleting, spending and contacting anyone stay outside the loop. The commit lands on the
  branch already checked out; `guard` refuses `main`/`master`.
