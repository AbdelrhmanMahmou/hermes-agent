# The deploy pipeline lands on the branch

- commit: (this commit)
- date: 2026-12-20

The runtime pipeline was committed on the owner's machine as part of `9db0a8d0` and never reached this
branch. It is now `deploy/`: `docker-compose.runtime.yml`, `deploy.sh`, `health.sh`, `rollback.sh` and
the deploy `README.md`.

**What needed adjusting for a normal clone:** nothing in the scripts. All three resolve their own
location and the repo from it, and every path they use has an environment override:

    HERE=$(cd "$(dirname "$0")" && pwd -P)
    REPO_DIR=${HERMES_REPO_DIR:-$(cd "$HERE/.." && pwd -P)}
    DATA_DIR=${HERMES_DATA_DIR:-$(cd "$REPO_DIR/.." && pwd -P)/hermes-data}

The one place that assumed the owner's checkout was a comment in the compose file naming
`~/Hermes-Workspace/hermes-agent/deploy/`. The defaults it describes are relative to the compose
file's own directory, so the comment now says that instead: the data dir sits beside the repo
(`<repo>/../hermes-data`) unless `HERMES_DATA_DIR` says otherwise.

`deploy/.state/` (the deploy lock, history and last-good marker) is added to `.gitignore`; it is
runtime state, not source.

`bash -n` clean on all three scripts. Nothing here is executed by the test suite, and nothing mounts
source code into the container: the image is the artifact and `/opt/data` is the only state.
