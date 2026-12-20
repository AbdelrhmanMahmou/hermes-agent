#!/usr/bin/env bash
# Copy the Well Architected framework into vendor/ from an upstream ref.
#
#   scripts/vendor-well-architected.sh [REF]     # default: the ref VENDORED.md records
#
# The tree is copied whole except the upstream README illustrations and its CI config, and
# VENDORED.md (our provenance note) is preserved across a re-copy. Nothing under vendor/ is
# hand-edited: a local edit would be lost here and could not be told apart from upstream.
set -euo pipefail

REF="${1:-9c71c926e07f8f7e8cdedf6d39b7ea1e9ed24e95}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="$ROOT/vendor/well-architected"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

curl -fsSL "https://github.com/DrHazemAli/well-architected/archive/${REF}.tar.gz" \
  | tar -xz -C "$STAGE" --strip-components=1

mkdir -p "$DEST"
find "$DEST" -mindepth 1 -maxdepth 1 ! -name VENDORED.md -exec rm -rf {} +
(cd "$STAGE" && tar -cf - --exclude='docs/assets' --exclude='.github' .) | (cd "$DEST" && tar -xf -)

echo "vendored well-architected at ${REF} into vendor/well-architected"
echo "now: python evals/wa_cost_probe.py && python scripts/wa gate check --mode scope"
