# The stream fixture declares its owner

- commit: (this commit)
- date: 2026-12-20

`tests/gateway/test_authority_stream.py` failed on both parameters, and not on anything it asserts
about the stream: the fixture's own probe raised before the receipt was written.

    FileNotFoundError: .../state/owned-effect.txt
    assert target.read_text() == 'owned-effect'

The fixture asks the model peer for one `terminal` call that writes that file, so a missing file means
the tool never ran. It is the owner/guest tier again, the same cause as `0aca493d71`: the child env
was whitelisted to `PATH, SYSTEMROOT, LANG, TZ` and never declared an owner, the session resolved to
`guest`, the guest tier strips `terminal` from the toolset, and the model's tool call had nothing to
run. Everything downstream of the effect - the tool events, the admission row, the terminal frame -
then had nothing to observe.

Set `HERMES_OWNER_ID=fixture-user` in the child env, which is what `gateway/owner_bootstrap.py:27`
tells an operator to do. `tests/gateway/test_authority_stream.py`: 2 passed in 39.64s (was 2 failed),
both parameters, including the `blocked` OS-socket-blockage path.

This is a fixture declaring who it runs as, not a change to any assertion.
