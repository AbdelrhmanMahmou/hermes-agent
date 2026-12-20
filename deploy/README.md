# deploy/ — how Hermes reaches the runtime

Three pieces, and only these three:

- **git** — `dev` is work in progress, `main` is what passed the gate, and every
  promotion is tagged `verified-<date>`. Nothing else may reach the runtime.
- **the runtime container** (`docker-compose.runtime.yml`) — runs an image built
  from a verified tag. It has his data and his keys, and no source code.
- **the deploy container** — outside the runtime, sees only docker, runs the
  scripts below. It survives a broken runtime, which is the whole point.

## The four commands

| command | what it actually does |
|---|---|
| `/updatedev` | `deploy/deploy.sh --latest` — fetch tags, take the newest `verified-*`, build `hermes-runtime:<sha>`, swap the container, run the health check. Healthy: stays. Unhealthy: restores the image that was running and reports why. |
| `/update` | Not a deploy. Pull upstream, merge into `dev`, run the gate (ruff + build/tsc + pytest + WhatsApp gate), and only if it is green: commit, tag `verified-<date>`, push, then run `deploy/deploy.sh --latest`. Upstream never lands on the runtime without the gate. |
| `/rollback` | `deploy/rollback.sh` — back to the previous deploy that passed health (or `--to verified-X`). Same health check, same auto-restore. It can only land on a tag that already passed once. |
| `/status` | `deploy/deploy.sh status` — running image, last good tag, last five deploys, plus the fast health check. `status --full` also sends the WhatsApp test message. |

Commands come from his number only, and a second one is refused while a deploy
is running (one lockfile, `deploy/.state/deploy.lock`).

## Files

| file | job |
|---|---|
| `docker-compose.runtime.yml` | The runtime: `hermes-runtime:<sha>`, `command: ["gateway","run"]`, data dir at `/opt/data`, `env_file` for his secrets, `restart: unless-stopped`, no code mount, no published ports. |
| `deploy.sh` | Promote a verified tag (build → swap → health → keep or restore). Also `status`. Idempotent, refuses concurrent runs, writes `.state/history` and `.state/last-good`. |
| `health.sh` | "Is the bot working?" Container up → gateway answers → agent answers a nonce → `hermes send` delivers to his WhatsApp. Optional `--require-reply SECS` for the inbound half. |
| `rollback.sh` | Previous verified deploy, same code path as a deploy (`deploy.sh --image-sha`), so it cannot invent a target. |

## What the health check proves, and what it does not

1. **container running** — the container is up.
2. **gateway answering** — `hermes gateway status` reports the supervised gateway
   running inside the container.
3. **agent answers** — a real one-shot turn (`hermes chat --oneshot`) has to come
   back with a nonce. This covers config, model provider and keys, and the agent
   loop. If the llm-router is down, this is the check that catches it.
4. **channel delivers** — `hermes send --to whatsapp` has to put a message on his
   phone. This covers the bridge being connected and the session still decrypting.

It does **not** prove an inbound WhatsApp message is processed and answered:
nothing on the machine can create a real inbound without his phone.
`--require-reply SECS` closes that gap by waiting in `state.db` for a message from
him followed by an assistant message. Use it when he is at the phone; it is off by
default.

There is no HTTP health endpoint in this pipeline, on purpose.

## What he must do by hand, once

1. **Stop the native gateway.** Two runtimes must never share one data dir.
   `hermes gateway stop` (and `hermes gateway uninstall` if the launchd service
   should not come back), then `hermes gateway status` must say it is not running.
2. **Point the model at the host router.** Inside a container `127.0.0.1` is the
   container, not his Mac. In `hermes-data/config.yaml` replace every
   `http://127.0.0.1:8642/v1` with `http://host.docker.internal:8642/v1`
   (10 places today: `model.base_url`, `providers.custom.base_url`,
   `auxiliary.compression`, `auxiliary.tts_audio_tags`, `fallback_providers[]`,
   `model_aliases.*`). The llm-router itself stays on the host, in its LaunchAgent.
   If the router binds `127.0.0.1` only, it must also accept connections from the
   Docker bridge, otherwise the container cannot reach it (see "not verified").
3. **Bootstrap the first tag.** The pipeline only deploys `verified-*` tags. Tag
   the commit that is running today once, by hand:
   `git tag verified-$(date +%F) && git push origin verified-$(date +%F)`.
4. **First deploy:** `deploy/deploy.sh --latest` from the Mac (or from the deploy
   container with the repo mounted read-write so it can fetch). The first build is
   long: the image compiles SQLite, node, Python and the frontends.
5. **Watch it once:** `docker logs -f hermes`. The first start also runs `npm install`
   for the WhatsApp bridge into the data dir, and reuses the paired session in
   `hermes-data/whatsapp/`, so no re-pairing should be needed.

No secrets are in any file here: the keys stay in `hermes-data/.env`, which is
mounted, never copied.

## What I could not verify

Everything below was written against the code and the docs, but not executed
against a real docker, because this environment has none. Check these on the first
run and fix before trusting the pipeline:

- **docker / docker compose on his Mac** — never exercised. `deploy.sh` accepts
  either `docker compose` or `docker-compose`.
- **the image build** — never run here. `deploy.sh` builds from `git archive <sha>`
  (`.dockerignore` drops `.git`, so a plain tree is a valid context).
- **the compose starting the gateway** — never run. It follows the project's own
  `docker-compose.yml` (`gateway run`, s6 supervision, `/opt/data`, `HERMES_UID/GID`).
- **`hermes gateway status` wording** — `health.sh` greps for "Gateway is running".
  That string comes from `hermes_cli/gateway.py`, not from a live container. If the
  wording changes, the check fails loudly instead of passing silently.
- **`hermes chat --oneshot -Q --source tool`** — the one-shot path and the `tool`
  source tag are documented, not observed. The `--require-reply` query ignores
  sessions with `source='tool'` so the health turn cannot satisfy its own check; if
  that tag is stored differently, `--require-reply` will never pass (it fails
  loudly, it does not pass falsely).
- **`hermes send --to whatsapp` from inside the container** — depends on the bridge
  owning its port inside the container and on the first-start `npm install`.
- **the reply check SQL** — the schema (`messages.role/timestamp`, `sessions.id/source`)
  is read from `persistence/sqlite/_schema_ddl.py`, not run against his `state.db`.
- **`host.docker.internal` reaching the llm-router** — depends on how the router
  binds and on Docker Desktop's host proxy. Test with
  `docker exec hermes curl -sS http://host.docker.internal:8642/v1/models`.
- **macOS host networking** — `network_mode: host` is not usable on Docker Desktop,
  which is why the compose uses bridge networking plus `extra_hosts`.

## Troubleshooting

- `FAIL: gateway is not running` right after a deploy: `docker logs --tail 200 hermes`.
  The most common cause is the model base_url still pointing at `127.0.0.1`.
- A deploy that fails and restores the old image prints `restored <image> (health ok)`.
  If it prints `IT IS ALSO UNHEALTHY`, the problem is not the new tag — look at the
  router, the WhatsApp session, or the data dir.
- Images pile up (a few GB each). Prune by hand when needed:
  `docker images hermes-runtime` then `docker rmi hermes-runtime:<old-sha>`.
