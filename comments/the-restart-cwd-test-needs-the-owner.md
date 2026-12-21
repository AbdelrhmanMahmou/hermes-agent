# The restart cwd test needs the owner, because a guest no longer gets the terminal

- commit: (this commit)
- date: 2026-12-21
- file: tests/gateway/test_session_terminal_cwd_restart.py

`tests/gateway/test_session_terminal_cwd_restart.py` failed 3 of 3 on this branch and passes on the
upstream base. The product is right; the fixture was written when every admitted sender got the
platform toolset.

**Mechanism, measured:** the fixture admits Telegram user `202` through `TELEGRAM_ALLOWED_USERS` and
declares `platform_toolsets: {telegram: ['terminal']}`. On this branch an admitted sender who is not
the owner is a guest, and a guest's turn is built from the utility tier (`gateway/guest_tier.py`,
`ROLE_TOOLSETS[GUEST] = UTILITY_TOOLSETS`), not from the platform toolset. So the model stub's
`terminal` call came back as:

    Tool 'terminal' does not exist in this session. Available tools: free_games, reminder,
    tool_call, tool_describe, tool_search, video_read

and the test's `json.loads(tool_outputs[1])['output']` hit an empty string, since a refusal is not a
JSON tool result. The subject of the test - a chat's `cd` surviving a gateway restart - is an owner
property, so the fixture now declares `HERMES_OWNER_ID='202'` alongside the allowlist. Nothing about
the assertions or the daemon changed; 3 passed in 43.50s.

Same family as the `hold_stream` fixture fix: the scenario needs the role the capability is for, and
the branch is where that role is now decided.
