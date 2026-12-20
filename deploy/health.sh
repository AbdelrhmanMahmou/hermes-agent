#!/usr/bin/env bash
# health.sh — "is the bot actually working?" for the Hermes runtime container.
#
# Four checks, in the order that makes a failure readable:
#   1. the container is running
#   2. the gateway inside it answers `hermes gateway status` (supervised, alive)
#   3. the agent answers a message: a real one-shot turn returns our nonce
#      (proves config, provider/keys, model reachability, the agent loop)
#   4. the channel delivers: `hermes send` puts a message on his WhatsApp
#      (proves the bridge is connected and the session still decrypts)
#
# What this does NOT prove by itself: that an inbound WhatsApp message is
# processed and answered. Nothing on the machine can create a real inbound
# without his phone. `--require-reply SECS` closes that gap: after the test
# message is sent it waits for a message from him in state.db followed by an
# assistant message in the same window. Use it when he is at the phone.
#
# Exit 0 = healthy, 1 = unhealthy (reason on stderr and in the last line).
set -uo pipefail

CONTAINER=${HERMES_CONTAINER_NAME:-hermes}
TARGET=${HERMES_HEALTH_TARGET:-whatsapp}
STATUS_TIMEOUT=${HERMES_HEALTH_STATUS_TIMEOUT:-30}
AGENT_TIMEOUT=${HERMES_HEALTH_AGENT_TIMEOUT:-180}
SEND_TIMEOUT=${HERMES_HEALTH_SEND_TIMEOUT:-120}
REPLY_TIMEOUT=0
SEND=1
QUIET=0
JSON=0
TMPBASE=${TMPDIR:-/tmp}
OUT=""
STARTED_AT=$(date +%s)

usage() {
    cat <<'EOF'
usage: health.sh [options]

  --container NAME      container to check (default: hermes, or $HERMES_CONTAINER_NAME)
  --target TARGET       hermes send target (default: whatsapp, or $HERMES_HEALTH_TARGET)
  --no-send             skip the WhatsApp delivery check
  --require-reply SECS  also wait SECS for a real inbound from him plus a reply
  --status-timeout SECS gateway status timeout (default 30)
  --agent-timeout SECS  one-shot agent turn timeout (default 180)
  --send-timeout SECS   hermes send timeout (default 120)
  --json                machine-readable result on stdout
  -q, --quiet           only print the failure reason
  -h, --help            this text
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --container) CONTAINER=$2; shift 2 ;;
        --target) TARGET=$2; shift 2 ;;
        --no-send) SEND=0; shift ;;
        --require-reply) REPLY_TIMEOUT=$2; shift 2 ;;
        --status-timeout) STATUS_TIMEOUT=$2; shift 2 ;;
        --agent-timeout) AGENT_TIMEOUT=$2; shift 2 ;;
        --send-timeout) SEND_TIMEOUT=$2; shift 2 ;;
        --json) JSON=1; shift ;;
        -q|--quiet) QUIET=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "health.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
done

say() { [ "$QUIET" -eq 1 ] || printf '%s\n' "$*"; }
ok()  { say "  ok    $*"; }
fail() {
    printf 'FAIL: %s\n' "$*" >&2
    if [ "$JSON" -eq 1 ]; then
        printf '{"ok": false, "reason": "%s"}\n' "$(printf '%s' "$*" | tr -d '"\\')"
    fi
    exit 1
}

# run_to SECS CMD... — run CMD with a wall-clock limit that works on macOS and
# Linux alike (neither `timeout` nor `gtimeout` can be assumed on a Mac).
# Output goes to $OUT; returns CMD's status, or 124 on timeout. Stdin is kept
# (<&0) because a background job would otherwise read /dev/null.
run_to() {
    local secs=$1 pid i rc
    shift
    "$@" >"$OUT" 2>&1 <&0 &
    pid=$!
    i=0
    while kill -0 "$pid" 2>/dev/null; do
        if [ "$i" -ge "$secs" ]; then
            kill -TERM "$pid" 2>/dev/null
            sleep 2
            kill -KILL "$pid" 2>/dev/null
            wait "$pid" 2>/dev/null
            return 124
        fi
        sleep 1
        i=$((i + 1))
    done
    wait "$pid"
    rc=$?
    return $rc
}

OUT=$(mktemp "${TMPBASE%/}/hermes-health.XXXXXX") || exit 1
trap 'rm -f "$OUT"' EXIT INT TERM

command -v docker >/dev/null 2>&1 || fail "docker is not on PATH here"

# 1. container running ------------------------------------------------------
say "1/4 container running"
running=$(docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null || true)
[ "$running" = "true" ] || fail "container '$CONTAINER' is not running (docker inspect says: ${running:-missing})"
ok "$CONTAINER is running"

# 2. gateway answers --------------------------------------------------------
say "2/4 gateway answering"
rc=0
run_to "$STATUS_TIMEOUT" docker exec -T "$CONTAINER" hermes gateway status || rc=$?
if [ "$rc" -eq 124 ]; then
    fail "hermes gateway status did not answer within ${STATUS_TIMEOUT}s"
fi
if ! grep -q 'Gateway is running' "$OUT"; then
    fail "gateway is not running inside $CONTAINER: $(tr '\n' ' ' <"$OUT" | cut -c1-300)"
fi
ok "gateway is up"

# 3. the agent answers ------------------------------------------------------
say "3/4 agent answers a message"
NONCE="DEPLOY-$(date +%Y%m%d%H%M%S)-$$"
rc=0
run_to "$AGENT_TIMEOUT" docker exec -T "$CONTAINER" hermes chat --oneshot -Q --source tool \
    -q "Reply with exactly this and nothing else: $NONCE" || rc=$?
if [ "$rc" -eq 124 ]; then
    fail "the agent did not answer within ${AGENT_TIMEOUT}s"
fi
if [ "$rc" -ne 0 ]; then
    fail "hermes chat exited $rc: $(tr '\n' ' ' <"$OUT" | cut -c1-300)"
fi
if ! grep -q "$NONCE" "$OUT"; then
    fail "the agent answered, but not with the expected token: $(tr '\n' ' ' <"$OUT" | cut -c1-300)"
fi
ok "agent answered in $(( $(date +%s) - STARTED_AT ))s"

# 4. the channel delivers ---------------------------------------------------
MARK_SENT=0
if [ "$SEND" -eq 1 ]; then
    say "4/4 whatsapp delivery"
    MARK_SENT=$(date +%s)
    MSG="deploy check $NONCE"
    rc=0
    run_to "$SEND_TIMEOUT" docker exec -T "$CONTAINER" hermes send --to "$TARGET" --json "$MSG" || rc=$?
    if [ "$rc" -eq 124 ]; then
        fail "hermes send --to $TARGET did not finish within ${SEND_TIMEOUT}s"
    fi
    if [ "$rc" -ne 0 ]; then
        fail "hermes send --to $TARGET exited $rc: $(tr '\n' ' ' <"$OUT" | cut -c1-300)"
    fi
    ok "message delivered to $TARGET"
else
    say "4/4 whatsapp delivery  (skipped: --no-send)"
fi

# 5. optional: a real inbound and a reply ----------------------------------
if [ "$REPLY_TIMEOUT" -gt 0 ]; then
    [ "$MARK_SENT" -gt 0 ] || fail "--require-reply needs the send check (drop --no-send)"
    say "waiting up to ${REPLY_TIMEOUT}s for a message from him and a reply"
    PYFILE=$(mktemp "${TMPBASE%/}/hermes-health-sql.XXXXXX") || fail "cannot write a temp file"
    cat >"$PYFILE" <<'PYEOF'
import sqlite3, sys
since = float(sys.argv[1])
con = sqlite3.connect("/opt/data/state.db", timeout=5)
rows = con.execute(
    "SELECT m.role, m.timestamp FROM messages m "
    "JOIN sessions s ON s.id = m.session_id "
    "WHERE m.timestamp > ? AND m.role IN ('user','assistant') "
    "AND COALESCE(s.source,'') != 'tool' "
    "ORDER BY m.timestamp", (since,)).fetchall()
con.close()
seen_user = False
for role, _ts in rows:
    if role == "user":
        seen_user = True
    elif role == "assistant" and seen_user:
        print("REPLIED")
        break
PYEOF
    deadline=$(( $(date +%s) + REPLY_TIMEOUT ))
    answered=0
    while [ "$(date +%s)" -lt "$deadline" ]; do
        rc=0
        run_to 30 docker exec -i -T "$CONTAINER" python3 - "$MARK_SENT" <"$PYFILE" || rc=$?
        if [ "$rc" -eq 0 ] && grep -q REPLIED "$OUT"; then
            answered=1
            break
        fi
        sleep 5
    done
    rm -f "$PYFILE"
    [ "$answered" -eq 1 ] || fail "no inbound message from him and no reply within ${REPLY_TIMEOUT}s"
    ok "inbound processed and answered"
fi

if [ "$JSON" -eq 1 ]; then
    printf '{"ok": true, "container": "%s", "nonce": "%s", "seconds": %s}\n' \
        "$CONTAINER" "$NONCE" "$(( $(date +%s) - STARTED_AT ))"
else
    say "HEALTHY ($CONTAINER, $(( $(date +%s) - STARTED_AT ))s)"
fi
exit 0
