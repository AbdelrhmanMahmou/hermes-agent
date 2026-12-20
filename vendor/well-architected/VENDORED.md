# Vendored: Well Architected 1.0.2

Upstream: https://github.com/DrHazemAli/well-architected at `9c71c926e07f` (`v1.0.2-5-g9c71c92`,
2026-12-17). License: MIT (see `LICENSE`); original skills keep their own authorship and license,
listed in `tools/repo/originals.txt` and `tools/repo/translation-only.txt`.

## What is here

The framework as published: `skills/` (143 skills in 14 categories), `references/` (57 chapters),
`hooks/` (the guardrail scripts), `tools/`, `templates/`, `packages/` (the `wa` CLI source),
`docs/cli/`, and its own `.well-architected/gate.yaml` and `.claude-plugin/marketplace.json`.

## What is not here

- `.git` and the upstream history: the framework is a dependency, not a fork.
- `docs/assets/` (4 MB of README illustrations) and `packages/*/node_modules`, `packages/*/dist`.
  The build output is produced by `python scripts/wa` on first run and is gitignored.

## How it is used

`python scripts/wa ...` runs the CLI (`scripts/wa` builds it once, then execs it). The skill at
`skills/software-development/well-architected/SKILL.md` is the only surface the agent loads; the
rest is reached through the CLI. Nothing in the agent core imports anything from this tree, so a
session that never runs `wa` pays nothing for it.

The framework's command guard (`hooks/scripts/block_risky_commands.py`) is **not** wired into
`approval/`: `evals/wa_cost_probe.py` measures it against this repository's own detector and finds
it adds no command the repository misses.

## Updating

Re-copy the tree from a newer upstream tag, update the commit above, and run
`python evals/wa_cost_probe.py` plus `python scripts/wa gate check --mode scope`. Do not hand-edit
anything under this directory: a local edit is lost on the next copy and cannot be told apart from
upstream.
