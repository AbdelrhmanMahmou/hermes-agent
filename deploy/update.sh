#!/usr/bin/env bash
# update.sh — the /update promotion: upstream into dev, the gate, dev into main, a tag, a deploy.
#
#   update.sh                 the whole promotion
#   update.sh --no-deploy     promote and push, but leave the runtime alone
#   update.sh --no-gate       skip the gate (debugging only: it can promote unverified work)
#
# What it will not do: touch a dirty tree, merge over a conflict, promote anything the gate has not
# passed, or deploy a tag it did not just create. Upstream never reaches the runtime any other way.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd -P)
REPO_DIR=${HERMES_REPO_DIR:-$(cd "$HERE/.." && pwd -P)}
STATE_DIR=${HERMES_DEPLOY_STATE:-$HERE/.state}
DEV=${HERMES_DEV_BRANCH:-dev}
MAIN=${HERMES_MAIN_BRANCH:-main}
ORIGIN=${HERMES_ORIGIN:-origin}
UPSTREAM=${HERMES_UPSTREAM_REMOTE:-upstream}
UPSTREAM_BRANCH=${HERMES_UPSTREAM_BRANCH:-main}
GATE_LOG=$STATE_DIR/gate.log
REASON="manual"
DEPLOY=1
GATE=1

log() { printf '[update] %s\n' "$*"; }
die() { printf '[update] ERROR: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --no-deploy) DEPLOY=0; shift ;;
        --no-gate) GATE=0; shift ;;
        --reason) REASON=$2; shift 2 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        *) echo "update.sh: unknown option: $1" >&2; exit 2 ;;
    esac
done

mkdir -p "$STATE_DIR"
printf '*\n' >"$STATE_DIR/.gitignore"

git -C "$REPO_DIR" rev-parse --git-dir >/dev/null 2>&1 || die "not a git checkout: $REPO_DIR"
[ -z "$(git -C "$REPO_DIR" status --porcelain)" ] \
    || die "the tree is dirty; commit or stash first (a promotion must be a commit, not a working copy)"

# --- 1. upstream into dev -------------------------------------------------
log "fetching $ORIGIN and $UPSTREAM"
git -C "$REPO_DIR" fetch --prune "$ORIGIN" || die "git fetch $ORIGIN failed"
git -C "$REPO_DIR" remote get-url "$UPSTREAM" >/dev/null 2>&1 \
    && git -C "$REPO_DIR" fetch --prune "$UPSTREAM" || log "no '$UPSTREAM' remote; skipping the upstream merge"

git -C "$REPO_DIR" checkout "$DEV" || die "cannot check out $DEV"
git -C "$REPO_DIR" merge --ff-only "$ORIGIN/$DEV" >/dev/null 2>&1 || true

if git -C "$REPO_DIR" remote get-url "$UPSTREAM" >/dev/null 2>&1; then
    if ! git -C "$REPO_DIR" merge --no-edit "$UPSTREAM/$UPSTREAM_BRANCH"; then
        git -C "$REPO_DIR" merge --abort || true
        die "merging $UPSTREAM/$UPSTREAM_BRANCH into $DEV conflicts; resolve it by hand, then run /update again"
    fi
fi

# --- 2. the gate ----------------------------------------------------------
run_stage() {
    local name=$1; shift
    log "gate: $name"
    printf '\n== %s ==\n' "$name" >>"$GATE_LOG"
    if ! "$@" >>"$GATE_LOG" 2>&1; then
        tail -n 40 "$GATE_LOG" >&2
        die "gate failed at: $name (full log: $GATE_LOG). $DEV is left as it is; nothing was promoted"
    fi
}

if [ "$GATE" -eq 1 ]; then
    : >"$GATE_LOG"
    run_stage lint python scripts/check
    if command -v pnpm >/dev/null 2>&1 && [ -d node_modules ]; then
        run_stage js pnpm -r check
    else
        log "gate: js skipped (no pnpm or no node_modules here)"
    fi
    if [ -n "${HERMES_GATE_TESTS:-}" ]; then
        # shellcheck disable=SC2086
        run_stage tests scripts/run_tests.sh $HERMES_GATE_TESTS
    else
        run_stage tests scripts/run_tests.sh tests/
    fi
else
    log "gate SKIPPED (--no-gate): this promotion is unverified"
fi

# --- 3. promote dev into main, tag it ------------------------------------
git -C "$REPO_DIR" checkout "$MAIN" || die "cannot check out $MAIN"
git -C "$REPO_DIR" merge --ff-only "$DEV" \
    || die "$MAIN cannot fast-forward to $DEV; someone else moved $MAIN. Rebase $DEV onto it and run /update again"

TAG="verified-$(date +%Y-%m-%d.%H%M)"
git -C "$REPO_DIR" tag -a "$TAG" -m "$TAG: gate green on $DEV ($REASON)" || die "cannot tag $TAG"
SHA=$(git -C "$REPO_DIR" rev-parse "$TAG^{commit}")
log "promoted $DEV -> $MAIN as $TAG ($SHA)"

# --- 4. push, then deploy what was pushed --------------------------------
git -C "$REPO_DIR" push "$ORIGIN" "$DEV" "$MAIN" || die "push failed; the tag is local only and nothing was deployed"
git -C "$REPO_DIR" push "$ORIGIN" "$TAG" || die "pushing $TAG failed; nothing was deployed"
log "pushed $DEV, $MAIN and $TAG"

[ "$DEPLOY" -eq 1 ] || { log "--no-deploy: the runtime still runs what it ran before"; exit 0; }
exec "$HERE/deploy.sh" "$TAG" --no-fetch --reason "promotion $TAG ($REASON)"
