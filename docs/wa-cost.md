# What the Well Architected integration costs and saves

The framework was adopted to cut model calls. This is the measurement, taken on the branch that
adopts it, with `python evals/wa_cost_probe.py` (2026-12-20, base `c30368d268`).

Four tasks this bot actually runs. Each is driven through the real code with a counting stand-in for
the model, or compared against the real detectors, so the numbers are a property of the tree and not
of a description.

| Task | Model calls before | after | What the framework changed |
|---|---|---|---|
| A reminder from a message | 0 | 0 | nothing: `awareness/` already settles it by rule |
| The morning briefing | 1 | 1 | nothing: `briefing/` already judges only the band between its floor and `floor * JUDGE_BAND` |
| A permission question | 19 guardian calls over 44 commands | 19 | nothing: the framework's guard catches no command the repository misses |
| A code change: finding the rule it must follow | 3.0 calls, 754 tokens, answers 1 of 8 | 2.0 calls, 1,572 tokens, answers 8 of 8 | the one real saving |

## Task by task

**Reminder.** Three chats that used to go wrong - a repetition with no hour, a reference six turns
back, and the word the person is refusing - run through `awareness.before_turn` with a judge that
counts its own invocations. Every one is settled by rule: **0 model calls**, before and after. The
integration does not touch `awareness/`, and the probe asserts that by diffing the branch.

**Briefing.** One fixture where an item lands in the judgement band (`hn` is the only source that
declares a judge). **1 model call**, before and after. The integration does not touch `briefing/`.

**Permission.** 44 commands through `approval.detection.detect_dangerous_command` and
`detect_hardline_command` beside the framework's `block_risky_commands`:

- 8 blocked outright, before any model is asked;
- 19 sent to the guardian model, which is the call this task could have saved;
- 13 caught by the framework's guard, and **0 of them are commands the repository misses**;
- guardian calls the framework saves: **0**.

The framework's guard is a strict subset of a 1,915-line detector that also de-obfuscates quoting,
ANSI-C escapes, heredocs and `env -S` payloads. Wiring it in would have added a rule that fires on
nothing new, so `approval/` is untouched (ADR 0003). Two destructive shapes in the corpus
(`truncate -s 0 /etc/passwd`, `shred -u /etc/shadow`) are caught by neither detector; that is
recorded, not fixed here.

**Code change.** Eight engineering topics a change can turn on (idempotency, retry budget, a
migration, a cache, tenant authorization, payload size, model release, row recovery). Two policies:

- *before*: one `search_files` for the topic's words, then the two best hits read whole - 3 calls;
- *after*: `wa check plan "<topic>"`, then `wa skills brief <skill>` - 2 calls.

| | calls | tokens | answers the topic |
|---|---|---|---|
| search the repository | 3.0 | 754 | 1 of 8 |
| route to the owning skill | 2.0 | 1,572 | 8 of 8 |

The token count goes **up** and that is the honest shape of this saving: the repository has no
architecture material, so its own search returns the nearest markdown it can find - "make order
creation idempotent" matched `skills/creative/baoyu-infographic/references/styles/knolling.md` -
and the agent then reasons from the model with nothing on the table. The framework's 1,572 tokens
are the rule and its checker. A third fewer calls, twice the tokens, and the tokens are an answer.

## What it costs

- **One skill index line per API call.** `- well-architected: Route a change to its owning
  architecture rule and checks.` is 79 characters, about 20 tokens on every call of every
  conversation, because the skills index is in the system prompt. Everything else in the framework
  is reached through the CLI and costs nothing until used.
- **18 MB and 1,820 files** under `vendor/well-architected`, excluded from ruff, the code-health
  ratchet and the in-process guards (vendored code is not ours to lint).
- **A build on first use**: Node 22+, `npm ci` and `npm run build` once, then `scripts/wa` execs the
  built CLI.

## Re-running

```bash
python evals/wa_cost_probe.py                 # the four tasks, as a table
python evals/wa_cost_probe.py --json          # the same, machine-readable
python evals/wa_cost_probe.py --only permission
```

The probe needs Python 3.11+ and, for the reminder and briefing tasks, the repository's own
dependencies (`ruamel.yaml`, `pyyaml`); the permission and code-change tasks need only the standard
library plus `rg` and Node for `wa`.

## The whole build

The four tasks above measure a task. `evals/wa_project_bench.py` measures a project: one small
service (schema, data layer, API, UI, tests) built twice, once with the framework as the path and
once the way the bot works today. Run on this branch, 2026-12-20:

| | model calls | tokens | own tests | defects the checks found |
|---|---|---|---|---|
| without the framework | 20 | 35,283 | pass | 3 (2 migration findings, 1 SQL injection) + the API's authorization surface never declared, so nothing could judge it |
| with the framework | 5 | 12,105 | pass | 0 |

- **4.0x fewer model calls, 2.9x fewer tokens** across the build.
- Both builds pass their own tests. The defects the checks found are the ones the tests never
  looked for, which is the framework's own claim stated as a number.
- Per unit, the unguarded build spends 4 calls (search, read the two best hits whole, write, review)
  and the guarded build 1 (write, with the brief already in front of it). The framework's router,
  brief and checks cost no model call at all.

The number is a property of the path, not of a model's competence: the code each arm writes is
authored once per unit, as the code that follows the rule it was given or the code a model writes
with no rule at all. What the harness measures is what each path asks the model to read and decide,
and what the checks find in the result. `python evals/wa_project_bench.py --json` prints the same
numbers with the per-unit ledger.
