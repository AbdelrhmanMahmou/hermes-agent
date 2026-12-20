# An unstamped config is not version zero

- commit: (this commit)
- date: 2026-12-20

Every gateway boot on a config with no `_config_version` printed:

    config migration skipped: This config predates version 12 (~2 years old) and can no longer be
    auto-migrated. Back up ~/.hermes/config.yaml and run `hermes setup` to regenerate ...

That is wrong, and the repository says so in two places. `hermes_cli/config_version_stamp.py:27`
documents a missing stamp as "``None`` when config.yaml parsed but carries no ``_config_version``
key (a never-stamped current-schema file, not an ancient install)". And
`hermes_cli/config_migrations.py:1354` applies the floor only to an explicit version:

    floor_refused = has_explicit_version and current_ver < SUPPORT_FLOOR_VERSION and ...

`hermes_cli/post_update.py` did not agree with either. It turned `None` into `0` before the check:

    current_ver = 0 if stamp is None else stamp
    if current_ver < SUPPORT_FLOOR_VERSION and not adopt:      # 0 < 12, always

So a hand-written config, or one a targeted writer made without stamping, was refused as two years
old, every migration it was due was skipped, and the operator got a message telling them their
config was ancient. The `adopt` escape hatch only covered the browser-env and LSP cases.

The check is `has_explicit_version` now, the same rule the migration pass itself uses. Measured on
the fixture's boot: the message is gone (`grep -c "predates version 12"` -> 0) and the config comes
out stamped `_config_version: 60` instead of untouched.

`tests/hermes_cli/test_config.py` and `test_post_update.py`: 190 passed, 4 skipped.
