"""Left-core recovery at gateway start: the plugins that left core, installed per home.

Split out of ``gateway/run_startup.py``, which was over its line cap. ``run_startup`` re-exports
both names so the callers that import them from there keep working.
"""

from __future__ import annotations

from pathlib import Path

def recover_left_core_in(home: Path, *, hydrate_secrets: bool = True) -> list[str]:
    """Install the catalog plugin of every feature that left core (Home Assistant) *home* uses, and every
    catalog platform plugin whose credentials *home* has (:mod:`hermes_cli.catalog_platforms`), in *home*'s
    runtime scope (its config, secrets and allow_lazy_installs); once per process per home and settings
    fingerprint. Returns the installed plugin names. Blocking: call it off the event loop."""
    from gateway.run import _profile_runtime_scope
    from hermes_cli.catalog_platforms import recover_in
    from hermes_cli.left_core_migration import defer_startup_notice, recover_at_startup
    with _profile_runtime_scope(Path(home), hydrate_secrets=hydrate_secrets):
        return recover_at_startup(gateway_start=True) + recover_in(Path(home), report=defer_startup_notice)


def recover_left_core_at_gateway_start() -> bool:
    """Left-core migration for the homes whose platform config the runner loads first: the launch
    home and the default root (the multiplex primary; a named launcher is then served as a
    secondary). Every secondary runs :func:`recover_left_core_in` before its plugins are discovered,
    so a platform plugin it gets starts its adapter in the same gateway start. True when a plugin
    that ships a gateway platform was installed: platform config loaded before it lacks the platform."""
    from hermes_cli.left_core_migration import LEFT_CORE, gateway_start_lock_budget
    from hermes_constants import get_default_hermes_root, get_hermes_home
    # The launch home too runs in its own scope: a multiplexing config load already armed fail-closed
    # secret reads, so an unscoped install read of its own .env raised. Its sources were hydrated at boot.
    launch = Path(get_hermes_home())
    with gateway_start_lock_budget():  # another installer holds the start back at most this long, in all
        installed = recover_left_core_in(launch, hydrate_secrets=False)
        root = Path(get_default_hermes_root())
        if root.resolve() != launch.resolve():
            installed += recover_left_core_in(root)
    moved = {feature.plugin for feature in LEFT_CORE if not feature.platform}
    return any(name not in moved for name in installed)  # every catalog platform install ships one
