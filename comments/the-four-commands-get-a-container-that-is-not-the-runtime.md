# The four commands get a container that is not the runtime

- commit: (this commit)
- date: 2026-12-21

`deploy/` had the deploy script, the health check and the rollback, and the README described four
commands that nothing answered. Two pieces were missing: the promotion path (`/update`) and the
thing that listens.

**`deploy/update.sh` - the promotion.** Upstream into `dev`, the gate, `dev` fast-forwards `main`,
`verified-<date>.<hhmm>` is tagged on `main`, both branches and the tag are pushed, and only then
`deploy.sh` runs on the tag it just created. It refuses a dirty tree (a promotion must be a commit,
not a working copy), aborts a conflicting upstream merge instead of leaving half-merged files, and
on a failed gate it leaves `dev` where it is and promotes nothing - the log tail and the full
`.state/gate.log` path are the report. The JS stage is skipped where pnpm or `node_modules` is
absent, so the script says what it skipped rather than silently passing.

**`deploy/updater.py` - the listener.** Stdlib only, no Hermes import, no model, no keys: a control
bot has to work when the thing it repairs is broken. Four commands, mapped to the scripts, run one
at a time by a single-threaded loop plus the deploy lock. The allowlist is a Telegram user id
(`HERMES_DEPLOY_ADMIN_IDS`); a stranger's message is logged and ignored, and an empty allowlist
stops the process at startup rather than answering anyone. Replies carry the exit code and the
output, trimmed to the platform's message limit.

**Why its own bot token.** Two processes polling one token get `409 Conflict` and each steals the
other's updates. `updater.env.example` says so next to the key.

**`docker-compose.deploy.yml` + `Dockerfile.updater`.** Repo mounted at its own host path (the
daemon resolves paths on the host, so a container path would mount the wrong directory into the
runtime), docker socket, no data dir, no model keys, `restart: unless-stopped`.

`tests/deploy/test_updater_control.py` pins the parts that can be pinned without docker: the
command grammar, that a non-allowlisted sender never runs anything, that an empty allowlist answers
nobody, the reply on an unknown command, the exit code in a failed reply, the chunking, and that
every command points at a script that exists. `bash -n` is clean on all four scripts.
