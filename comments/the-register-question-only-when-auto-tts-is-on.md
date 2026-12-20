# The register question only when auto-TTS is on

- commit: (this commit)
- date: 2026-12-20

`2656ecb0` made the reply register a model decision and awaited it inside the delivery path. The
await landed **before** the cheap gate: `_wants_auto_tts` asked the model for a register on every
reply, including the chats where auto-TTS is off and the answer cannot change anything.

That is what broke `tests/gateway/test_authority_automation.py`: a held turn's delivery now waited
on a model call it had no use for, and the `/loop` tick queued behind it was delivered instead of
dropped when the loop stopped or was replaced. Bisect: good `5b699fef`, bad `2656ecb0`.

The fix keeps the register work and moves the question behind the gate it was always meant to sit
behind - `_should_auto_tts_for_chat` first, the model call only when that is true. The rest of the
condition is unchanged.

Before: 3 failed, 1 passed. After: 3 passed, 1 failed, and the one that still fails is a different
cause - see below.

**Still open:** `test_terminal_completion_commits_while_ordinary_daemon_model_is_held` now fails on
`config migration skipped: This config predates version 12 ... can no longer be auto-migrated`. The
fixture writes a config with no `_config_version`, and the gateway refuses it. That is a second
regression in the same suite, not this one, and it is next.
