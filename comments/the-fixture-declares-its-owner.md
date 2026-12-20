# The fixture declares its owner

- commit: (this commit)
- date: 2026-12-20

`test_terminal_completion_commits_while_ordinary_daemon_model_is_held` failed with "producer ACK
bypassed canonical durable FIFO". The cause is not the FIFO, the admission or the watcher: it is
that this gateway is fail-closed about who the owner is, the fixture never said who that is, so its
sender was a guest, and a guest gets no shell.

The proof, measured by probing the turn's own decision in the fixture's daemon:

    PROBE turn_role role='guest' authorized=True user_id='fixture-user'
    PROBE toolsets role='guest' enabled=[... 'terminal' ...]
        -> (['cronjob', 'reminder', 'free_games', 'brief', 'todo', 'search', 'web',
             'tts', 'vision', 'clarify'], None)

The sender is authorized and still a guest, and the guest tier resolves the toolset without
`terminal` - the configured list has it, the role removes it. With no `terminal` the model's
`background: True` call never spawns a process, so no watcher is ever registered, no completion
event is ever produced, and the FIFO assertion has nothing to find. Every earlier probe agrees with
that: `_register_completion_watcher`, `arm_process_watcher`, `_watch_process` and
`_deliver_completion_notification_scoped` were all never reached. The other three modes pass because
none of them needs a shell.

Why it passed before this branch: `ca270f84` has no owner/guest tier, so its caller was the owner by
default. This branch added the tier and left the fixture without an owner.

The fix is the documented one, not a weakened assertion: the fixture declares
`HERMES_OWNER_ID=fixture-user` in its child environment, which is exactly what
`gateway/owner_bootstrap.py:27` tells an operator to do. `tests/gateway/test_authority_automation.py`:
4 passed in 62.20s.

**Left open, and it is a product question, not this test:** an install with no `HERMES_OWNER_ID` and
no `home_channel` never records an owner, so the person who installs it is a guest - no shell, no
files, no memory - until they set one. `gateway/owner_bootstrap.py` argues that fail-closed is
correct and that `record_owner_from_home` only fires for the home chat a stranger is not in. That
argument is the design's; changing it is a decision for the owner, not a fix to slip in here.
