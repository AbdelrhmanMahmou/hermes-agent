# evals: measure the build, not the question

- commit: `953da764`
- date: 2026-12-20

A measurement that answers a different question than the one asked is worse than no measurement, because it gets quoted. The question was never "does a rule cost fewer calls than a search" - it was "does a project built this way cost less".

So the harness builds one. Real files, real tests, real checks on both finished trees, and a per-unit ledger so anyone can see where the calls went and disagree with the assumptions instead of with the total.

First run: 20 calls and 34,363 tokens without the framework, 5 calls and 12,105 with. Both pass their own tests; only the unguarded build ships the blocking index, the interpolated query, and an API whose authorization surface was never declared, so nothing could judge it.
