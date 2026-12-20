#!/usr/bin/env bash
# rollback.sh — go back to the tag that was running before the current one.
#
#   rollback.sh                    back to the previous good deploy
#   rollback.sh --to verified-X    back to a specific tag from the history
#   rollback.sh --list             what it could go back to
#
# It never guesses: the target must be a successful deploy recorded in
# deploy/.state/history, so a rollback can only land on something that already
# passed the health check once. The swap, the health check and the auto-restore
# are the same code path as a deploy (deploy.sh --image-sha).
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd -P)
STATE_DIR=${HERMES_DEPLOY_STATE:-$HERE/.state}
HISTORY=$STATE_DIR/history
LAST_GOOD=$STATE_DIR/last-good
DEPLOY=$HERE/deploy.sh

TO=""
LIST=0
REPLY_WAIT=""

log() { printf '[rollback] %s\n' "$*"; }
die() { printf '[rollback] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
usage: rollback.sh [--to TAG_OR_SHA] [--list] [--require-reply SECS]
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --to) TO=$2; shift 2 ;;
        --list) LIST=1; shift ;;
        --require-reply) REPLY_WAIT=$2; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "rollback.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

[ -x "$DEPLOY" ] || die "deploy.sh not found or not executable: $DEPLOY"
[ -f "$HISTORY" ] || die "no deploy history yet ($HISTORY): there is nothing to roll back to"

CURRENT_SHA=""
if [ -f "$LAST_GOOD" ]; then
    CURRENT_SHA=$(awk '{print $1}' "$LAST_GOOD")
fi

fmt_ts() {
    if date -d "@$1" '+%Y-%m-%d %H:%M' >/dev/null 2>&1; then
        date -d "@$1" '+%Y-%m-%d %H:%M'
    elif date -r "$1" '+%Y-%m-%d %H:%M' >/dev/null 2>&1; then
        date -r "$1" '+%Y-%m-%d %H:%M'
    else
        printf '%s' "$1"
    fi
}

if [ "$LIST" -eq 1 ]; then
    log "deploys that passed health (newest last):"
    awk '$4=="ok"' "$HISTORY" | while read -r ts sha tag result; do
        mark=""
        [ "$sha" = "$CURRENT_SHA" ] && mark="  <- current"
        printf '  %s  %s  %s%s\n' "$(fmt_ts "$ts")" "$sha" "$tag" "$mark"
    done
    exit 0
fi

if [ -n "$TO" ]; then
    line=$(awk -v t="$TO" '$4=="ok" && ($2==t || $3==t) {l=$0} END {print l}' "$HISTORY")
    [ -n "$line" ] || die "'$TO' is not in the history as a successful deploy; see --list"
else
    # the newest successful deploy that is not the one running now
    line=$(awk -v cur="$CURRENT_SHA" '$4=="ok" && $2!=cur {l=$0} END {print l}' "$HISTORY")
    [ -n "$line" ] || die "no earlier successful deploy to return to; see --list"
fi

set -- $line
SHA=$2
TAG=$3
[ "$SHA" != "$CURRENT_SHA" ] || die "that is the deploy that is already running ($SHA)"

log "rolling back to $TAG ($SHA)"
if [ -n "$REPLY_WAIT" ]; then
    exec "$DEPLOY" --image-sha "$SHA" --tag "$TAG" --reason rollback --require-reply "$REPLY_WAIT"
fi
exec "$DEPLOY" --image-sha "$SHA" --tag "$TAG" --reason rollback
