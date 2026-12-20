# Well Architected as the path, not a skill beside it

The framework in `vendor/well-architected` is not a reference an agent may consult. It is the
route a change takes: the router names the skill that owns the change before any code is written,
the skill's brief is what the turn reads instead of deriving architecture from scratch, and the
skill's deterministic check is what decides whether the change is right.

Five things run, and none of them is a model call.

## 1. Route before code

`gateway/architecture_turn.py` runs at the turn seam, beside the awareness layer, before the model
is asked anything:

```
message -> architecture.task.is_code_change -> architecture.route.owner_for -> architecture.note.build
```

- `task` answers one question deterministically: an act (`add`, `fix`, `migrate`, `ضيف`, `صلح`)
  on a code surface (a path, a file type, or a word for a part of a system). A question about code
  is not a change to it.
- `route` runs `python scripts/wa check plan "<the change>" --json`, which returns the owning skill,
  the checks it ships and the exact commands. Then `skills brief <skill>` returns the sections of
  that skill that change a decision - about 1.2k tokens against a 4.5k-token file, measured by the
  framework itself.
- `note` is the few lines that ride the current user message as a sidecar: the owning skill, the
  brief, the check command, and the plan id when the change turns on more than one decision.

The note rides the user message and never the system prompt, because the prompt prefix is cached per
conversation and mutating it re-keys every call of the conversation.

Every step is silent on failure. A router that cannot read a change must never be the reason a
message went unanswered. The route and the brief are cached under `.well-architected/cache/route`
(14 days), so a repeated ask costs one file read and no process.

## 2. The check is the gate

`architecture/check_map.py` holds one table: which changed file is judged by which deterministic
check. `scripts/check_wa.py` runs it as the `wa` lane of `scripts/check`, so a failing check stops
the commit - the same way a lint failure does, and through the same hook.

| Changed file | Check |
|---|---|
| `*.sql`, `*/migrations/*` | `schema-migrations/migration-lint` |
| added source files | `injection-defense/injection-scan` |
| `k8s/`, `helm/`, `manifests/` YAML | `kubernetes-workloads/k8s-lint` |
| `.well-architected/plans/*.yaml` | `checked-plan/plan-contract` |

Two limits are deliberate. The injection scanner reports what it finds in the file it is given, so
it judges added files only - on a modified file it would fail a commit for code this branch never
wrote. And when the vendored CLI has not been built, the lane passes and says so: the framework is
an addition to the lint lane, and a missing build must not block a commit the repository's own
checks would pass.

The repository gate (`wa gate check`, configured by `.well-architected/gate.yaml`) is the `wa-gate`
lane: the framework's configured checks plus this repository's own smoke entries. `scripts/check`
stays the blocking lint lane; the gate is the second one, and neither replaces the other.

## 3. A multi-step change gets a plan file

A change that turns on more than one decision gets a plan id from the router, and the note carries
the three commands that bind it:

```
python scripts/wa plan init <id> --objective "<what done means>"
python scripts/wa plan brief <id>     # before the first edit
python scripts/wa plan check <id>     # before the push
```

The plan is a file, so a compaction does not cost the reasoning again - which is the failure a long
build pays for most often. The turn does not create the plan itself: most turns are a question
about a change, and a turn that writes files on a question is a turn with a side effect nobody
asked for.

## 4. A new project starts from `wa create`

```
python scripts/wa create <name> --yes --dir <path>
```

It lays down the docs, the hooks (secret scan, risky-command block, format-on-edit) and the gate and
leak configs. The point is that a new project starts with the same rules the existing ones are
checked against, instead of acquiring them later.

The note carries it: a message that reads as a new project ("build a new service from scratch", "مشروع
جديد") gets the `wa create` line above its skill, because the scaffold is the first decision and it
is cheaper than adding the hooks and configs after the fact.

## 5. The references are read on demand

`vendor/well-architected/references/` holds 57 long-form chapters, one behind each rule. They are
never loaded wholesale: the brief names the chapter when the reasoning matters, and the note says
so. A skill that is read whole is ~4.5k tokens; a brief is ~1.2k; a reference chapter is read only
when the brief says the decision needs it.

## Where the framework adds nothing

- **The command guard.** `approval/detection` is deeper than `hooks/scripts/block_risky_commands.py`:
  1,915 lines that de-obfuscate quoting, ANSI-C escapes, heredocs and `env -S` payloads. Over a
  44-command corpus the framework's guard caught 13 commands and 0 that the repository misses
  (`evals/wa_cost_probe.py`, ADR 0003). `approval/` is untouched.
- **Runtime message reading.** `awareness/` already settles a message by rule before any model call.
- **The skill index.** Exactly one line is added to the skills index: about 20 tokens on every call
  of every conversation. Everything else in the framework is reached through the CLI.

## The measurement, on a whole project

`evals/wa_project_bench.py` builds one small service twice - schema, data layer, API, UI, tests -
once with the framework as the path and once the way the bot works today, and reports calls, tokens,
what the checks caught, and whether the project's own tests pass in both.

The unguarded build searches the repository, reads the two best hits whole, writes from its own
knowledge and reviews what it wrote: four calls a unit, and nothing declares the architecture, so no
check can judge it. The guarded build routes (no call), reads the brief, writes from it, and runs
the check: one call a unit, plus one per failing check.

Re-run it with `python evals/wa_project_bench.py` (or `--json`). The numbers from the run on this
branch are in `docs/wa-cost.md`.

The honest shape of the saving: it is in the *build*, not in a single change. One change saved a
third of its calls and doubled its tokens (the tokens were the rule, where the search had returned
unrelated markdown). Across a build the route and the brief replace two exploration calls per unit,
and the check replaces the review - and the defects it catches are the ones a build otherwise ships.
