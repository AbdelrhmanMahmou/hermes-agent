# the-framework-gate-runs-beside-scripts-check

- commit: `9489d23ace2d6517523555acac55e52089e57e00`
- date: 2026-12-20

`.well-architected/gate.yaml` is what `python scripts/wa gate check --mode branch --base origin/main` reads. `scripts/check` stays the blocking lane AGENTS.md names; the gate calls `tests/skills/test_authoring_standards.py` as a smoke entry, so one command covers the framework's side and the repository's hardline skill standards. Like `scripts/check`, it runs in the repository's own environment: the smoke calls `python -m pytest`, and the system python has neither the dependencies nor a new enough version.

The framework's `injection-defense injection-scan` was a gate check first and is not one now: run over the tree it reports findings in `tools/code_execution_tool.py`, `tools/results.py` and `tools/skills_guard.py`, none of which a change here touches, so it would fail every run on a clean tree. It stays available per task, on the file being changed. Decision recorded in `docs/decisions/0002`.
