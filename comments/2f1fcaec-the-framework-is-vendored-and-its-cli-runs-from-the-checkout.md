# the-framework-is-vendored-and-its-cli-runs-from-the-checkout

- commit: `2f1fcaec87593285b352a61e241f2c72b3106b5b`
- date: 2026-12-20

Well Architected 1.0.2 (`9c71c926`) is copied under `vendor/well-architected` with its own README illustrations and CI config left out. `scripts/vendor-well-architected.sh` re-copies it from a ref, so an update is one command and never a hand edit.

`scripts/wa` is the only entry point: it checks Node 22+, builds the vendored package once under a lock (`npm ci`, then `npm run build`) and execs the built CLI. The build output is gitignored.

Vendored Python is excluded from `ruff`, from the code-health ratchet (`PY_EXCLUDE`/`TS_EXCLUDE`) and from the in-process guards' tracked-file list: a vendored file that violates a rule is fixed upstream or re-vendored, never edited in place. That is the whole reason the tree can be 1,820 files without changing what CI judges.
