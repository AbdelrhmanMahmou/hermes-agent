"""The gateway's background chores, one function each.

Split out of ``gateway/run.py``, which was over its line cap. Each of these is one chore the
housekeeping thread runs on its own interval; the thread that schedules them, and the wrapper that
keeps a failing chore from stopping the loop, stay in run.py because that is where the loop is.
"""

from __future__ import annotations

import logging

from agent.async_utils import safe_schedule_threadsafe

logger = logging.getLogger(__name__)


def channel_directory(adapters, loop) -> None:
    from gateway.channel_directory import build_channel_directory
    if loop is not None:
        # build_channel_directory is async (Slack web calls) and this is a background thread:
        # schedule onto the gateway loop and wait briefly so refresh failures still log.
        fut = safe_schedule_threadsafe(
            build_channel_directory(adapters), loop, logger=logger,
            log_message="Channel directory refresh scheduling error")
        if fut is not None:
            fut.result(timeout=30)


def misfire_catch_up(cron_provider, adapters, loop) -> None:
    """External cron providers only: fire jobs whose time passed with no external fire delivered (dead
    loopback hop). No-op for the built-in ticker; enforces misfire_grace_minutes; CAS claim de-dupes."""
    from cron.scheduler_provider import fire_overdue_jobs
    caught_up = fire_overdue_jobs(cron_provider, adapters=adapters, loop=loop)
    if caught_up:
        logger.info("Misfire catch-up: fired %d overdue job(s)", caught_up)


def curator_tick(idle_fence=None) -> None:
    """The idle poll: the curator (gated by curator.interval_hours), then plugin idle tasks (their own intervals)."""
    from hermes_cli.plugins_idle_tasks import run_idle_jobs
    run_idle_jobs(idle_for_seconds=float("inf"), on_summary=lambda msg: logger.info("curator: %s", msg), fence=idle_fence)


def memory_trim() -> None:
    """Messaging-gateway counterpart to the TUI idle reaper; timer lane: full GC only once idle (#139763)."""
    from hermes_cli.mem_trim import trim_memory_when_idle
    trim_memory_when_idle(reason="messaging gateway housekeeping")


def checkpoint_prune() -> None:
    """Checkpoint store retention + size cap on a live timer; ``auto_prune_from_config`` gates on
    ``checkpoints.auto_prune`` and the 24h ``.last_prune`` marker. Off the startup path because its
    ``git gc`` can block for tens of seconds on a large store."""
    from agent.checkpoints.maintenance import auto_prune_from_config
    auto_prune_from_config()
