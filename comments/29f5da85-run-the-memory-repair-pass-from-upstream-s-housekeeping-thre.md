# feat(gateway): run the memory repair pass from upstream's housekeeping thread

- commit: `29f5da8505896c09efd06944aeabcc014a4b9ef2`
- date: 2026-12-19

Ports the nightly memory pass onto this branch's housekeeping loop: an hourly tick that
calls run_if_due() against the served profile's <home>/memories, so the pass itself stays
daily while a restart neither re-runs it nor skips it. It also drains the owner-message
inbox, which is the only writer the memory layer has on this branch.

Not wired here, deliberately: the inbox *write* from the turn path. Upstream v1.0.6 does not
expose an owner-vs-guest role for messaging senders (the previous branch's resolve_user_role
is gone; owner_identity is about surfaces - Desktop, TUI, CLI, webapp - and pairing is an
allowlist with no public predicate). Writing every accepted message into the owner's memory
on that guess would be exactly the silent failure the inbox exists to prevent, so the write
waits for a role check rather than guessing one.

4 tests (the chore targets <home>/memories, a quiet pass logs nothing, a repair logs once, a
not-due tick is silent). ruff clean.
