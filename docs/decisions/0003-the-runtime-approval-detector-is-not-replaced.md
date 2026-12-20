---
status: accepted
date: 2026-12-20
decision-makers: [Abdelrahman Mahmoud]
consulted: []
informed: []
supersedes: null
revisit-by: null
---

# 0003. The runtime approval detector is not replaced

## Context and problem statement

The most direct way to remove model calls from a bot is to replace the model's judgement with a
rule. `approval/smart.py` is such a seam: in `approvals.mode: smart` a command that trips a pattern
and is not hardline goes to a guardian model, one call per command. The framework ships a
deterministic command guard (`hooks/scripts/block_risky_commands.py`) that looked like a drop-in
replacement for that judgement.

## Decision drivers

- Fewer guardian calls, without weakening what the gate catches.
- A security control is not the place to trade coverage for a saved call.

## Considered options

1. Replace the guardian step with the framework's guard.
2. Add the framework's guard as an extra floor in front of the guardian.
3. Measure the two against each other and adopt only if the framework catches something the
   repository does not.

## Decision outcome

Chosen option: **Option 3, and then nothing**: the framework's guard catches no command the
repository's detector misses, so it is not wired into `approval/` at all.

### Consequences

- Good: no change to a security path, and no regression in what the gate catches.
- Good: the measurement is committed (`evals/wa_cost_probe.py`), so the next person does not have
  to re-argue it.
- Bad: the guardian's one call per flagged command stays. A rule cannot safely make that call: the
  framework's guard only ever blocks, and blocking shapes the repository already blocks adds
  nothing, while *approving* by pattern is what the allowlist in `approval/floors.py` already does.
- Neutral: two destructive shapes in the corpus (`truncate -s 0 /etc/passwd`, `shred -u
  /etc/shadow`) are caught by neither detector. They are recorded here rather than fixed in this
  change, because widening the detector is a security decision of its own.

### Confidence

High for the comparison (44 commands, both detectors run in one process); the corpus is not the
whole space of commands, so a wider corpus could change the count, not the direction.

### Confirmation

`python evals/wa_cost_probe.py --only permission` prints the overlap: 44 commands, 8 blocked
outright by the repository, 19 sent to the guardian, 13 caught by the framework's guard, 0 of them
missed by the repository. Guardian calls the framework saves: 0.

## Pros and cons of the options

### Option 1 - replace the guardian

- Good, because every flagged command would cost no model call.
- Bad, because the framework's 8 patterns cannot carry the decision: they are a subset of this
  repository's 1,915-line detector and they never approve.

### Option 2 - add it as a floor

- Good, because it is additive and cheap.
- Bad, because it adds a rule that fires on nothing new: dead weight in the security path, which
  `AGENTS.md` rejects ("hooks with no concrete consumer").

### Option 3 - measure first

- Good, because the answer is evidence rather than intuition, and it is re-runnable.
- Bad, because it took a corpus to answer a question that a glance at the pattern tables nearly
  answered.

## Advice received

| Who (role) | Date | Advice | Followed? Why / why not |
|------------|------|--------|-------------------------|
| Owner | 2026-12-20 | The guardrails apply to the work; keep what the bot does intact | Yes: the guardrail governs the work, and the runtime path is unchanged |

## Related

- Related ADRs: 0001, 0002
- Supporting material: `evals/wa_cost_probe.py`, `approval/detection/patterns.py`
