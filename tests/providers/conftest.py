"""Restore the process-wide provider registry around every test in this directory.

These tests install fake provider plugins, so they clear ``providers``' module globals to isolate
themselves. Clearing without restoring leaked into every later file in the same session: after
``test_provider_plugin_concurrent_scan.py`` ran, the built-in profiles were gone and
``test_transport_parity.py``'s Kimi case lost its ``reasoning_effort`` (18 failures in a directory run,
0 when either file ran alone). The snapshot is taken before the test and put back after it.
"""

from __future__ import annotations

import pytest

_DICT_GLOBALS = ("_REGISTRY", "_ALIASES", "_HOME_LAYERS")


@pytest.fixture(autouse=True)
def _restore_provider_registry():
    import providers

    saved = {name: dict(getattr(providers, name)) for name in _DICT_GLOBALS
             if isinstance(getattr(providers, name, None), dict)}
    saved_cache = getattr(providers, "_PROVIDER_LIST_CACHE", None)
    saved_discovered = getattr(providers, "_discovered", None)
    try:
        yield
    finally:
        for name, value in saved.items():
            current = getattr(providers, name, None)
            if isinstance(current, dict):
                current.clear()
                current.update(value)
        if hasattr(providers, "_PROVIDER_LIST_CACHE"):
            providers._PROVIDER_LIST_CACHE = saved_cache
        if hasattr(providers, "_discovered"):
            providers._discovered = saved_discovered
