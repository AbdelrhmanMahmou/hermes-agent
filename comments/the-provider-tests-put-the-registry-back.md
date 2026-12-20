# The provider tests put the registry back

- commit: (this commit)
- date: 2026-12-20

`tests/providers` was 19 failed / 144 passed as a directory, and every one of those files passed on its
own. The failures were not in the files that broke: they were in `test_transport_parity.py`, which lost
its provider profiles to a test that ran earlier in the same process.

`_reset_providers()` in `test_provider_plugin_concurrent_scan.py` and `test_provider_plugin_update.py`
clears the process-wide registry so their fake plugins start from a clean slate:

    providers._REGISTRY.clear()
    providers._ALIASES.clear()
    providers._HOME_LAYERS.clear()
    providers._PROVIDER_LIST_CACHE = None
    providers._discovered = False

Nothing put them back, so every later file in the session ran without the built-in profiles. The first
casualty was the Kimi transport-parity case:

    assert kw.get("reasoning_effort") == "high"
    E   AssertionError: assert None == 'high'

Bisected to the two files: `test_provider_plugin_concurrent_scan.py` + `test_transport_parity.py` = 8
failed, `test_provider_plugin_update.py` + `test_transport_parity.py` = 8 failed, either alone = green.

`tests/providers/conftest.py` now snapshots the registry globals before each test and restores them
after it. `tests/providers`: **19 failed -> 163 passed, 1 skipped**, and the two polluting files plus
`test_transport_parity.py` together: 16 passed, 1 skipped.
