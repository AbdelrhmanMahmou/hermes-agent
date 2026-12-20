# The two advisories

- commit: (this commit)
- date: 2026-12-20

The last two findings on the tree were advisory, and both were the same shape: a path built by
hand instead of through the function that owns it.

**`gateway/state_db.py` HX015.** `connect_state_db` opened `state.db` with a bare
`sqlite3.connect`. Nothing that byte-probes the file could see that connection's fd, so a probe
could cancel the locks of a connection it did not know about. It opens through
`hermes_cli.sqlite_safe_read.connect_tracked(path, tracking_path=path, ...)` now, which is the
remedy the check names.

**`reminders/engine.py` HX001.** `users_root` returned `Path.home() / ".hermes" / "users"`, which
ignores `HERMES_HOME`. It is `Path(get_hermes_home()) / "users"` now - the same location on a
default install, and the right one on any other.

`code health: 0 blocking, 0 advisory`; `scripts/check: 1 checks, ok`. 125 tests pass in
`tests/gateway/test_tracing.py` and `tests/reminders`.
