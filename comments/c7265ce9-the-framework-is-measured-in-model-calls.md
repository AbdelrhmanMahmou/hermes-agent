# the-framework-is-measured-in-model-calls

- commit: `c7265ce9877c2b6e9f9df93ff6277ceac0496b46`
- date: 2026-12-20

`evals/wa_cost_probe.py` runs four tasks and prints model calls and tokens for each side. The reminder and the briefing are driven through `awareness.before_turn` and `briefing.engine.build` with a judge that counts its own invocations, and the probe diffs the branch against its base to prove neither tree changed. The permission task runs 44 commands through `detect_dangerous_command`, `detect_hardline_command` and the framework's guard. The code-change task runs two policies over eight topics: one search plus the two best hits, versus `wa check plan` plus `wa skills brief`.

The result is not uniform and `docs/wa-cost.md` says so: 0 model calls saved on a reminder, 0 on a briefing, 0 on a permission question, and 1 of 3 calls saved on a code change (3.0 to 2.0, with tokens rising from 754 to 1,572 because the repository's own search answers 1 of 8 topics and the framework answers 8 of 8). The framework's cost is written down beside it: one 79-character index line on every call, 18 MB and 1,820 files under vendor/.
