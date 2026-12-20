---
name: well-architected
description: "Route a change to its owning architecture rule and checks."
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [architecture, design, review, checks, decisions, adr]
    related_skills: [requesting-code-review, systematic-debugging, simplify-code]
---

# Well Architected

The framework in `vendor/well-architected` holds 143 architecture skills, 63 deterministic checks
and a CLI that routes a task to the one skill that owns it. Read a brief, not a whole file, and let
a check settle what a rule can settle.

## When to Use

You do not decide whether to use it. `gateway/architecture_turn.py` runs the router on every
message that changes a codebase, before the model is asked anything, and the note that arrives with
the message carries the owning skill's brief and the check that will judge the change. This file is
the rule for what to do once that note is in front of you, and for the cases the router cannot read.

Reach for it by hand when a change turns on an engineering decision the router missed: a schema
migration, a retry or timeout budget, an authorization rule, a cache, a payload budget, an API
contract, a release gate, a data-recovery step. Do not route a change this repository already
answers in `AGENTS.md`, `SECURITY.md` or the developer guide; those stay the authority.

## The Ladder

1. The route already happened: the note names the owning skill and its check. When it did not (a
   turn that started elsewhere), route by hand: `python scripts/wa check plan "<the change>" --json`
   returns the owning skill, the checks it ships and the exact commands to run them.
2. Read the brief, not the file: `python scripts/wa skills brief <skill>`. A full skill averages
   about 3,600 tokens and the largest is near 9,000; the brief keeps the sections that change a
   decision and is about a third of that. Raise `--budget` when the workflow itself matters.
3. Run the check the skill ships before writing the code it would fail:
   `python scripts/wa check run <skill> <check> -- <file>`. On the change path it runs without being
   asked: `scripts/check` has a `wa` lane that judges the files a commit touches, and a failing
   check stops the commit.
4. For a change with more than one step, bind it to a plan:
   `python scripts/wa plan init <slug> --objective "<what done means>"`, then `plan verify` and
   `plan check`. The plan lives in a file, so a compaction does not cost the reasoning again.
5. Before pushing, `python scripts/wa gate check --mode branch --base origin/main` runs the
   framework's checks and the repository's own smoke entries from `.well-architected/gate.yaml`.

## Rules

- **This repository's rules win.** `AGENTS.md`, `SECURITY.md` and `scripts/check` outrank any
  framework skill. A skill is advice with a checker; a repository rule is a constraint.
- **Do not copy framework skills into `skills/`.** They are read through the CLI so the skill index
  stays one line per capability; a copied skill costs prompt tokens on every call and breaks the
  prompt-surface snapshot.
- **A decision that gets re-argued becomes a record.** Write it in `docs/decisions/` with
  `python vendor/well-architected/skills/enterprise-architecture/tools/adr_new.py "<title>"`, and
  one `comments/` entry per commit as this repository already does.
- **Do not wire the framework's command guard into `approval/`.** The repository's own
  `approval/detection` is deeper; `evals/wa_cost_probe.py` measures the overlap and finds the
  framework's guard adds no command the repository misses.
- The CLI needs Node 22+ and builds itself once (`npm ci`, then `npm run build` inside
  `vendor/well-architected`). Nothing in the agent core imports it.

## What It Costs

`evals/wa_cost_probe.py` counts model calls and tokens for a reminder, a briefing, a permission
question and a code change, before and after. `evals/wa_project_bench.py` builds one small service
twice - with the framework as the path, and the way the bot works today - and reports calls, tokens,
the defects the checks caught, and whether the project's own tests pass in both. Run both after
changing anything here.
