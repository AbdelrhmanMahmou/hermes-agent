---
status: accepted
date: 2026-12-20
decision-makers: [Abdelrahman Mahmoud]
consulted: []
informed: []
supersedes: null
revisit-by: 2027-03-20
---

# 0002. The framework gate runs beside scripts/check

## Context and problem statement

The framework ships a repository gate (`wa gate check`) driven by `.well-architected/gate.yaml`.
This repository already has a blocking lint lane, `python scripts/check`, which CI runs and which
AGENTS.md makes the authority. Two gates that disagree would be worse than either one: a contributor
would learn to run the one that passes.

## Decision drivers

- One command should judge a change, and it must be the one CI runs.
- A gate is only worth its config if it fails on something the other gate misses.

## Considered options

1. Replace `scripts/check` with `wa gate check`.
2. Keep `scripts/check` and add a gate config whose smoke entries call the repository's own gates,
   plus the framework checks that add coverage.
3. Do nothing; document the CLI and leave the gate to the developer's memory.

## Decision outcome

Chosen option: **Option 2**: `.well-architected/gate.yaml` calls
`tests/skills/test_authoring_standards.py` as a smoke entry, and `scripts/check` stays exactly what
AGENTS.md says it is.

The framework's `injection-defense injection-scan` was tried as a gate check first and removed: it
is a heuristic scanner, and on this tree it reports findings in files a change does not touch
(`tools/code_execution_tool.py`, `tools/results.py`, `tools/skills_guard.py`), so as a gate it fails
every run on a clean tree. It stays available per task on the file being changed, which is where a
finding can be acted on.

### Consequences

- Good: `python scripts/wa gate check --mode branch --base origin/main` is a single pre-push
  command that covers the repository's skill standards through the framework's gate.
- Good: no second lint lane, so no disagreement about what "green" means.
- Bad: the gate is not the whole lint lane; a contributor who runs only `wa gate check` misses
  ruff, the code-health ratchet and the framework's own heuristic scans. The skill says `scripts/check` remains the authority.
- Neutral: the framework's other 62 checks stay available per task, not per commit.

### Confidence

High. The gate config is four entries and its smoke command is the repository's own test.

### Confirmation

`python scripts/wa gate check --mode scope` exits 0 on a clean tree; `tests/skills/
test_authoring_standards.py` runs in it.

## Pros and cons of the options

### Option 1 - replace scripts/check

- Good, because there would be one gate.
- Bad, because the framework's gate does not run ruff or the code-health ratchet, so the
  replacement would weaken the lane it replaced.

### Option 2 - beside, with the repository's own gates as smoke

- Good, because each gate keeps the job it is good at.
- Bad, because there are two entry points to explain; the skill explains them.

### Option 3 - document only

- Good, because nothing new runs.
- Bad, because an unrun gate is a file that rots.

## Advice received

| Who (role) | Date | Advice | Followed? Why / why not |
|------------|------|--------|-------------------------|
| Owner | 2026-12-20 | Run its checks; keep existing behaviour intact | Yes: the gate adds coverage, `scripts/check` is untouched |

## Related

- Related ADRs: 0001, 0003
- Supporting material: `.well-architected/gate.yaml`, `vendor/well-architected/docs/cli/gate.md`
