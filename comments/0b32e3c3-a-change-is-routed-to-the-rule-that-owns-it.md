# a-change-is-routed-to-the-rule-that-owns-it

- commit: `0b32e3c30acb58b3a4a3ca297466247294175d1a`
- date: 2026-12-20

The skill is the framework's only agent-facing surface; everything else is reached through `scripts/wa`. It says what the framework is for (a change that turns on an engineering decision), what it costs, and the three things not to do: copy framework skills into `skills/` (a larger index is a cost on every call), treat a skill as outranking `AGENTS.md`/`SECURITY.md`, or wire the framework's command guard into `approval/`.

Adding it changes the skills index, so the committed prompt-surface snapshot needs `scripts/run-in-hermes-env python scripts/ci/prompt_surface.py render` before merge; the index line it adds is 79 characters, about 20 tokens per call.
