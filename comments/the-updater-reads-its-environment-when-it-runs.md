# The updater reads its environment when it runs

- commit: (this commit)
- date: 2026-12-21

The code-health ratchet found one real bug and five deliberate exceptions in the deploy container's
control bot.

**The bug (HX005).** `REPO` was built at import time from `HERMES_REPO_DIR`. A value captured at
import is the launch environment's value for the life of the process, so a restart with a different
mount, or a test that sets the variable, kept the old path. `repo_dir()` resolves it on every call,
and `run_command()` resolves its default there too, so nothing in the module reads the environment at
import. The test that pins it imports the module with every variable deleted (the failure this
prevents) and checks that `repo_dir()` follows the environment when it is read rather than when the
module loaded.

**The five exceptions (HX002 x4, PS-P06 x1).** The guard's remedy is config.yaml and the secret
scope. This process is the deploy container: its whole interface is the environment it is started
with, and it deliberately never imports the app's config loader - that is the reason it can still
answer when the runtime is the thing that is broken. Giving it a dependency on the app's config to
satisfy a lint rule would undo the point of the container. Each line carries a reviewed
`# health: allow` with that reason, and nothing else in the file is waived.

`tests/deploy/test_updater_control.py`: 9 tests.
