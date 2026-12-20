"""A debounced text batch must survive a SIGTERM instead of vanishing with the process."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from gateway.config import Platform
from gateway.platforms.event import MessageEvent, MessageType
from gateway.session import SessionSource
from gateway.shutdown_flush import spool_pending_text_batches


def _event(text: str, chat: str = "chat") -> MessageEvent:
    return MessageEvent(text=text, message_type=MessageType.TEXT,
                        source=SessionSource(platform=Platform.WHATSAPP, chat_id=chat, chat_type="dm"))


def _runner(adapter, monkeypatch, tmp_path):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    return SimpleNamespace(
        # gateway.run_watchers_idle._adapters reads runner.adapters as {platform: adapter}
        adapters={Platform.WHATSAPP: adapter},
        _session_key_for_source=lambda source: f"{source.platform.value}:{source.chat_id}")


def test_a_buffered_text_batch_is_spooled_for_the_next_start(tmp_path, monkeypatch):
    # The event is still inside its quiet period: no admission row, no transcript row, nothing for
    # boot recovery to find. The stop path must make it durable before the adapters close.
    adapter = SimpleNamespace(_pending_text_batches={"chat": _event("half-typed reply")})
    assert spool_pending_text_batches(_runner(adapter, monkeypatch, tmp_path)) == 1
    payloads = [json.loads(path.read_text()) for path in (tmp_path / "pending_messages").glob("*.json")]
    assert [payload["reason"] for payload in payloads] == ["shutdown_text_batch"]
    assert [payload["session_key"] for payload in payloads] == ["whatsapp:chat"]
    assert "half-typed reply" in json.dumps(payloads[0]["data"])


def test_a_batch_that_cannot_be_written_raises_instead_of_vanishing(tmp_path, monkeypatch):
    # Never swallowed: a short write means the message is neither admitted nor visibly unknown.
    adapter = SimpleNamespace(_pending_text_batches={"chat": _event("lost?")})
    monkeypatch.setattr("gateway.shutdown_flush.flush_overflow_to_file", lambda *a, **k: 0)
    with pytest.raises(RuntimeError, match="would be lost"):
        spool_pending_text_batches(_runner(adapter, monkeypatch, tmp_path))


def test_nothing_buffered_writes_nothing(tmp_path, monkeypatch):
    adapter = SimpleNamespace(_pending_text_batches={})
    assert spool_pending_text_batches(_runner(adapter, monkeypatch, tmp_path)) == 0
    assert not (tmp_path / "pending_messages").exists()


@pytest.mark.asyncio
async def test_a_real_gateway_stop_spools_the_batch_before_the_adapters_close(tmp_path, monkeypatch):
    """The deploy path: SIGTERM -> runner.stop() with the message still in its quiet period."""
    from unittest.mock import patch

    from tests.gateway.restart_test_helpers import make_restart_runner, make_restart_source

    flush_dir = tmp_path / "pending_messages"
    monkeypatch.setattr("gateway.shutdown_flush._get_flush_dir", lambda: flush_dir)
    runner, adapter = make_restart_runner()
    runner._restart_drain_timeout = 0.0
    event = MessageEvent(text="half-typed reply", message_type=MessageType.TEXT,
                         source=make_restart_source())
    adapter._pending_text_batches[adapter._text_batch_key(event)] = event
    with (patch("gateway.status.remove_pid_file"), patch("gateway.status.publish_runtime_status"),
          patch("agent.auxiliary_client.shutdown_cached_clients")):
        await runner.stop()
    payloads = [json.loads(path.read_text()) for path in flush_dir.glob("*.json")]
    assert [payload["reason"] for payload in payloads] == ["shutdown_text_batch"]
    assert "half-typed reply" in json.dumps(payloads[0]["data"])
