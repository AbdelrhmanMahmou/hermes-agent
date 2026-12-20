#!/usr/bin/env bash
# deploy.sh — put a verified tag on the runtime container, or say why not.
#
#   deploy.sh --latest              deploy the newest verified-* tag
#   deploy.sh verified-2026-12-20   deploy that tag
#   deploy.sh status [--full]       what is running, what was last good, history
#
# A deploy is: fetch tags -> refuse anything that is not verified-* -> build
# hermes-runtime:<sha> from that commit -> swap the container -> health check ->
# keep it, or restore the image that was running and exit non-zero.
#
# Only deploy.sh and rollback.sh touch the container, and they share one lock,
# so two deploys can never interleave.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd -P)
REPO_DIR=${HERMES_REPO_DIR:-$(cd "$HERE/.." && pwd -P)}
COMPOSE_FILE=${HERMES_COMPOSE_FILE:-$HERE/docker-compose.runtime.yml}
STATE_DIR=${HERMES_DEPLOY_STATE:-$HERE/.state}
CONTAINER=${HERMES_CONTAINER_NAME:-hermes}
IMAGE_PREFIX=${HERMES_IMAGE_PREFIX:-hermes-runtime}
DATA_DIR=${HERMES_DATA_DIR:-$(cd "$REPO_DIR/.." && pwd -P)/hermes-data}
ENV_FILE=${HERMES_ENV_FILE:-$DATA_DIR/.env}
HEALTH_SH=$HERE/health.sh
HISTORY=$STATE_DIR/history
LAST_GOOD=$STATE_DIR/last-good
LOCK=$STATE_DIR/deploy.lock

REBUILD=0
FETCH=1
RUN_HEALTH=1
REPLY_WAIT=""
REASON="manual"
IMAGE_SHA=""
SHA_TAG=""
MODE="deploy"
FULL_STATUS=0
TARGET=""

log()  { printf '[deploy] %s\n' "$*"; }
die()  { printf '[deploy] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
usage:
  deploy.sh --latest                 deploy the newest verified-* tag
  deploy.sh verified-YYYY-MM-DD      deploy that tag
  deploy.sh status [--full]          show what is running (--full also sends the test message)

options:
  --rebuild             build the image even if hermes-runtime:<sha> already exists
  --no-fetch            do not run `git fetch --tags` first
  --no-health           skip the health check (debugging only; leaves a broken runtime up)
  --require-reply SECS  pass --require-reply to health.sh
  --reason TEXT         recorded in the history line (e.g. "chat /updatedev")
  --image-sha SHA       deploy an image by commit sha; SHA must appear in the history
  --tag TAG             with --image-sha: the tag to record for it
  -h, --help            this text

environment:
  HERMES_REPO_DIR       checkout to build from        (default: the repo above deploy/)
  HERMES_COMPOSE_FILE   compose file                  (default: deploy/docker-compose.runtime.yml)
  HERMES_DATA_DIR       his data dir, mounted at /opt/data (default: <repo>/../hermes-data)
  HERMES_ENV_FILE       env file for the container    (default: <data>/.env)
  HERMES_CONTAINER_NAME container name                (default: hermes)
  HERMES_IMAGE_PREFIX   image name before the colon   (default: hermes-runtime)
  HERMES_DEPLOY_STATE   where the lock/history live   (default: deploy/.state)
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --latest) TARGET="--latest"; shift ;;
        status) MODE="status"; shift ;;
        --rebuild) REBUILD=1; shift ;;
        --no-fetch|--offline) FETCH=0; shift ;;
        --no-health) RUN_HEALTH=0; shift ;;
        --require-reply) REPLY_WAIT=$2; shift 2 ;;
        --reason) REASON=$2; shift 2 ;;
        --image-sha) IMAGE_SHA=$2; shift 2 ;;
        --tag) SHA_TAG=$2; shift 2 ;;
        --full) FULL_STATUS=1; shift ;;
        -h|--help) usage; exit 0 ;;
        -*) echo "deploy.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
        *) [ -z "$TARGET" ] || { echo "deploy.sh: more than one tag given" >&2; exit 2; }
           TARGET=$1; shift ;;
    esac
done

[ -f "$COMPOSE_FILE" ] || die "compose file not found: $COMPOSE_FILE"
[ -x "$HEALTH_SH" ] || die "health.sh not found or not executable: $HEALTH_SH"
command -v docker >/dev/null 2>&1 || die "docker is not on PATH"

if docker compose version >/dev/null 2>&1; then
    compose() { docker compose "$@"; }
else
    command -v docker-compose >/dev/null 2>&1 || die "neither 'docker compose' nor 'docker-compose' works"
    compose() { docker-compose "$@"; }
fi

mkdir -p "$STATE_DIR"
# the state dir is runtime data, never part of the repo
printf '*\n' >"$STATE_DIR/.gitignore"

# --- lock -----------------------------------------------------------------
lock() {
    if mkdir "$LOCK" 2>/dev/null; then
        printf '%s\n' "$$" >"$LOCK/pid"
        return 0
    fi
    local pid=""
    [ -f "$LOCK/pid" ] && pid=$(cat "$LOCK/pid" 2>/dev/null || true)
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        die "another deploy is already running (pid $pid). Refusing to start a second one."
    fi
    log "taking over a stale lock (pid ${pid:-unknown} is not running)"
    rm -rf "$LOCK"
    mkdir "$LOCK"
    printf '%s\n' "$$" >"$LOCK/pid"
}
unlock() {
    # only ever remove a lock this process owns; a second deploy's lock is not ours
    if [ -f "$LOCK/pid" ] && [ "$(cat "$LOCK/pid" 2>/dev/null || true)" = "$$" ]; then
        rm -rf "$LOCK"
    fi
}
trap 'unlock' EXIT INT TERM

# --- helpers --------------------------------------------------------------
export HERMES_UID=${HERMES_UID:-$(id -u)}
export HERMES_GID=${HERMES_GID:-$(id -g)}
export HERMES_CONTAINER_NAME=$CONTAINER
export HERMES_DATA_DIR=$DATA_DIR
export HERMES_ENV_FILE=$ENV_FILE

current_image() {
    docker inspect -f '{{.Config.Image}}' "$CONTAINER" 2>/dev/null || true
}

container_running() {
    [ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" = "true" ]
}

wait_running() {
    local i=0
    while [ "$i" -lt 60 ]; do
        container_running && return 0
        sleep 1
        i=$((i + 1))
    done
    return 1
}

compose_up() {
    HERMES_IMAGE=$1
    export HERMES_IMAGE
    compose -f "$COMPOSE_FILE" up -d --no-build --remove-orphans
}

build_image() {
    local sha=$1 image=$2 src
    if [ "$REBUILD" -eq 0 ] && docker image inspect "$image" >/dev/null 2>&1; then
        log "image $image already exists; skipping the build (use --rebuild to force)"
        return 0
    fi
    [ -d "$REPO_DIR/.git" ] || die "not a git checkout: $REPO_DIR"
    src=$(mktemp -d "${TMPDIR:-/tmp}/hermes-build.XXXXXX") || die "cannot create a build directory"
    # archive, not checkout: the live checkout is never touched by a deploy.
    git -C "$REPO_DIR" archive "$sha" | tar -x -C "$src" || { rm -rf "$src"; die "git archive $sha failed"; }
    log "building $image from $sha (this takes a while)"
    if ! docker build --tag "$image" --file "$src/Dockerfile" "$src"; then
        rm -rf "$src"
        die "docker build failed for $sha"
    fi
    rm -rf "$src"
}

run_health() {
    local extra=""
    [ -n "$REPLY_WAIT" ] && extra="--require-reply $REPLY_WAIT"
    # shellcheck disable=SC2086
    "$HEALTH_SH" --container "$CONTAINER" $extra
}

record() {
    local sha=$1 tag=$2 result=$3
    printf '%s %s %s %s %s\n' "$(date +%s)" "$sha" "$tag" "$result" "$REASON" >>"$HISTORY"
    if [ "$result" = "ok" ]; then
        printf '%s %s\n' "$sha" "$tag" >"$LAST_GOOD"
    fi
}

fmt_ts() {
    if date -d "@$1" '+%Y-%m-%d %H:%M' >/dev/null 2>&1; then
        date -d "@$1" '+%Y-%m-%d %H:%M'
    elif date -r "$1" '+%Y-%m-%d %H:%M' >/dev/null 2>&1; then
        date -r "$1" '+%Y-%m-%d %H:%M'
    else
        printf '%s' "$1"
    fi
}

# --- status ---------------------------------------------------------------
if [ "$MODE" = "status" ]; then
    img=$(current_image)
    if [ -n "$img" ]; then
        log "container:   $CONTAINER ($( [ "$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)" = "true" ] && echo running || echo stopped))"
        log "image:       $img"
    else
        log "container:   $CONTAINER (does not exist)"
    fi
    if [ -f "$LAST_GOOD" ]; then
        log "last good:   $(cat "$LAST_GOOD")"
    else
        log "last good:   none recorded yet"
    fi
    if [ -f "$HISTORY" ]; then
        log "history (newest last):"
        tail -n 5 "$HISTORY" | while read -r ts sha tag result why; do
            printf '  %s  %s  %s  %s  %s\n' "$(fmt_ts "$ts")" "$sha" "$tag" "$result" "${why:-}"
        done
    fi
    if [ "$FULL_STATUS" -eq 1 ]; then
        run_health
    else
        log "health: running the fast checks (no WhatsApp message; use status --full to send one)"
        "$HEALTH_SH" --container "$CONTAINER" --no-send
    fi
    exit 0
fi

# --- deploy ---------------------------------------------------------------
lock

if [ -n "$IMAGE_SHA" ]; then
    # rollback path: the sha must be one this script already deployed and kept.
    [ -n "$SHA_TAG" ] || die "--image-sha needs --tag"
    [ -f "$HISTORY" ] || die "no history: refusing --image-sha $IMAGE_SHA"
    awk -v sha="$IMAGE_SHA" '$2==sha && $4=="ok" {found=1} END {exit !found}' "$HISTORY" \
        || die "sha $IMAGE_SHA is not in $HISTORY as a successful deploy; refusing"
    SHA=$IMAGE_SHA
    TAG=$SHA_TAG
    log "deploying recorded image for $TAG ($SHA)"
else
    [ -n "$TARGET" ] || { usage >&2; die "give a tag, --latest, or status"; }

    # Refuse a non-verified ref before any network work.
    if [ "$TARGET" != "--latest" ]; then
        case "$TARGET" in
            verified-*) ;;
            *) die "refusing to deploy '$TARGET': only tags starting with 'verified-' may reach the runtime" ;;
        esac
        case "$TARGET" in
            verified-) die "refusing to deploy '$TARGET': that is not a tag name" ;;
        esac
    fi

    if [ "$FETCH" -eq 1 ]; then
        log "fetching tags from origin"
        GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" fetch --tags --prune origin \
            || die "git fetch failed (use --no-fetch to skip)"
    fi

    if [ "$TARGET" = "--latest" ]; then
        # Tags are date-named (verified-YYYY-MM-DD), so the newest name is the newest
        # deploy; version-sort keeps verified-2026-12-9 below verified-2026-12-10.
        TAG=$(git -C "$REPO_DIR" tag --list 'verified-*' --sort=-v:refname | head -n 1)
        [ -n "$TAG" ] || die "no verified-* tag exists yet in $REPO_DIR"
    else
        TAG=$TARGET
    fi

    case "$TAG" in
        verified-*) ;;
        *) die "refusing to deploy '$TAG': only tags starting with 'verified-' may reach the runtime" ;;
    esac
    case "$TAG" in
        verified-) die "refusing to deploy '$TAG': that is not a tag name" ;;
    esac

    SHA=$(git -C "$REPO_DIR" rev-parse -q --verify "refs/tags/$TAG^{commit}" || true)
    [ -n "$SHA" ] || die "tag '$TAG' is not in $REPO_DIR (fetch, or check the name)"
fi

IMAGE="$IMAGE_PREFIX:$SHA"
log "target: $TAG -> $SHA ($IMAGE)"

PREV_IMAGE=$(current_image)
if [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" = "$IMAGE" ] && container_running; then
    log "the runtime already runs $IMAGE"
    if [ "$RUN_HEALTH" -eq 0 ]; then
        log "nothing to do (--no-health)"
        exit 0
    fi
    # Quick check only: a repeat deploy must not ping his phone again.
    if "$HEALTH_SH" --container "$CONTAINER" --no-send; then
        log "nothing to do"
        exit 0
    fi
    log "the runtime already runs $IMAGE but the health check failed; continuing with a rebuild"
    REBUILD=1
fi

build_image "$SHA" "$IMAGE"

log "swapping the container to $IMAGE"
compose_up "$IMAGE"

if ! wait_running; then
    reason="container $CONTAINER did not come up within 60s"
    log "$reason"
    record "$SHA" "$TAG" failed
    if [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" != "$IMAGE" ] && docker image inspect "$PREV_IMAGE" >/dev/null 2>&1; then
        log "restoring the previous image: $PREV_IMAGE"
        compose_up "$PREV_IMAGE" || true
        wait_running || true
    fi
    die "deploy failed: $reason"
fi

if [ "$RUN_HEALTH" -eq 0 ]; then
    record "$SHA" "$TAG" ok
    log "deployed $TAG ($SHA) with --no-health: NOT verified"
    exit 0
fi

log "running the health check"
if run_health; then
    record "$SHA" "$TAG" ok
    log "healthy: $TAG ($SHA) is live"
    exit 0
fi

log "health check FAILED for $TAG ($SHA)"
record "$SHA" "$TAG" failed
restored=""
if [ -n "$PREV_IMAGE" ] && [ "$PREV_IMAGE" != "$IMAGE" ] && docker image inspect "$PREV_IMAGE" >/dev/null 2>&1; then
    log "restoring the previous image: $PREV_IMAGE"
    if compose_up "$PREV_IMAGE" && wait_running; then
        if "$HEALTH_SH" --container "$CONTAINER" --no-send; then
            restored="restored $PREV_IMAGE (health ok)"
        else
            restored="restored $PREV_IMAGE but IT IS ALSO UNHEALTHY"
        fi
    else
        restored="could not restore $PREV_IMAGE"
    fi
else
    restored="no previous image to restore"
fi
die "deploy of $TAG failed the health check; $restored"
