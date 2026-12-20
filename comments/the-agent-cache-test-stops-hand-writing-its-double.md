# The agent cache test stops hand-writing its double

- commit: (this commit)
- date: 2026-12-20

`tests/gateway/test_agent_cache.py::test_cached_desktop_agent_adopts_native_settings_without_rebuilding`
was failing on this tree: `AttributeError: 'types.SimpleNamespace' object has no attribute
'interim_assistant_messages_enabled'` at `gateway/session_execution.py:281`. The test stood a
SimpleNamespace in for `TurnContext`, and the turn grew fields the double never had - then
`ctx.AIAgent` (the class the fresh-build path constructs) was missing too.

The owning skill is `test-architecture`, and its rule is not "add the missing field": test data
states intent, and a double carries valid defaults so the test only says what it is about. So the
fix is the shape the rule asks for, not the smallest edit that turns the test green:

- the ctx is a real `TurnContext`, whose dataclass defaults carry every field the turn reads, so
  the next field the turn grows cannot break this test;
- the cache is seeded by a cold `_resolve_turn_agent` call instead of a hand-written cache entry,
  so the key cannot drift from the one the lookup computes - which is exactly what had happened:
  the signature now folds in `session.role`, `user_id`/`user_id_alt` and the cache-busting config,
  and the seeded key no longer matched;
- the fake agent is a recorder of the kwargs the turn passes, with the compressor this test's
  assertions are about (436000, so `auto` resolves to 427808).

The skill's two checks, both run:

    wa check run test-architecture flaky-report -- run1.xml run2.xml
    PASS: 0 flaky tests across 2 runs (limit 0), 0 consistently failing, 33 tests

    wa check run test-architecture diff-coverage -- coverage.xml change.diff --min 80
    PASS: no coverable changed lines (minimum 80%)
    tests/gateway/test_agent_cache.py: not in coverage report (22 added lines not measured)

The second one passes because the change is test-only; that is the tool saying it has nothing to
measure, not a claim that the new lines are covered. 33 tests pass in the file, twice.
