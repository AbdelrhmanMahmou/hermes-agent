"""Spans: what the work did, how long it took, and what it was under."""

from __future__ import annotations

import sqlite3
import types

import pytest

from gateway import event_log, tracing


@pytest.fixture()
def conn():
    connection = sqlite3.connect(":memory:")
    event_log.ensure_schema(connection)
    yield connection
    connection.close()


def test_a_span_records_its_duration_and_status(conn):
    with tracing.span(conn, "turn", channel="whatsapp", conversation_id="c1") as span:
        span.attributes["tools"] = 2
    rows = tracing.read_trace(conn, span.trace_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["name"] == "turn" and row["status"] == "ok"
    assert row["duration_ms"] >= 0
    assert row["attributes"]["tools"] == 2
    assert row["channel"] == "whatsapp"


def test_an_error_is_recorded_and_still_raised(conn):
    with pytest.raises(RuntimeError):
        with tracing.span(conn, "tool.call") as span:
            raise RuntimeError("boom")
    row = tracing.read_trace(conn, span.trace_id)[0]
    assert row["status"] == "error"
    assert "RuntimeError: boom" in row["attributes"]["error"]


def test_a_child_shares_the_trace_and_names_its_parent(conn):
    with tracing.span(conn, "turn") as parent:
        with parent.child("tool.call", tool="search"):
            pass
    rows = tracing.read_trace(conn, parent.trace_id)
    assert [row["name"] for row in rows] == ["turn", "tool.call"]
    assert rows[1]["parent_span_id"] == parent.span_id
    assert rows[1]["trace_id"] == parent.trace_id


def test_the_tree_shows_the_shape_of_the_work(conn):
    with tracing.span(conn, "turn") as parent:
        with parent.child("plan"):
            pass
        with parent.child("tool.call", tool="search"):
            pass
    text = tracing.render_tree(tracing.read_trace(conn, parent.trace_id))
    assert text.splitlines()[0].startswith("turn")
    assert text.splitlines()[1].startswith("  plan")
    assert text.splitlines()[2].startswith("  tool.call")


def test_recording_the_same_span_twice_does_not_double_it(conn):
    with tracing.span(conn, "turn") as span:
        pass
    assert tracing.record(conn, span) is False  # same source id: ignored
    assert len(tracing.read_trace(conn, span.trace_id)) == 1


def test_a_broken_connection_loses_the_span_and_nothing_else(conn):
    conn.close()
    with tracing.span(conn, "turn") as span:  # must not raise
        pass
    assert span.ended_at is not None


def test_no_connection_is_a_no_op():
    with tracing.span(None, "turn") as span:
        span.attributes["x"] = 1
    assert span.finish() is False


def test_slowest_puts_the_long_span_first(conn):
    with tracing.span(conn, "fast"):
        pass
    slow = tracing.span(conn, "slow")
    slow.started_at -= 5
    slow.finish()
    names = [row["name"] for row in tracing.slowest(conn)]
    assert names[0] == "slow"


def test_attributes_are_cut_not_stored_whole(conn):
    with tracing.span(conn, "turn", prompt="x" * 2000) as span:
        pass
    row = tracing.read_trace(conn, span.trace_id)[0]
    assert len(row["attributes"]["prompt"]) <= tracing._MAX_ATTRIBUTE_CHARS


def test_a_trace_that_does_not_exist_reads_empty(conn):
    assert tracing.read_trace(conn, "nope") == []


# ── the live seams ──────────────────────────────────────────────────────────


@pytest.fixture()
def wired(monkeypatch, conn):
    """Point tracing at an in-memory state database."""
    monkeypatch.setattr(tracing, "default_conn", lambda: conn)
    return conn


class _Agent:
    model = "test-model"
    session_id = "s1"
    _parent_session_id = None

    def __init__(self):
        self._turn_span = None


def test_a_turn_span_carries_what_identifies_it(wired):
    agent = _Agent()
    agent._turn_span = tracing.begin_turn_span(agent, "فكرني بكرة")
    agent._turn_span.finish()
    rows = tracing.read_trace(wired, agent._turn_span.trace_id)
    assert rows[0]["name"] == "turn"
    assert rows[0]["attributes"]["model"] == "test-model"
    assert rows[0]["attributes"]["subagent"] is False


def test_a_failing_turn_is_marked_and_still_raises(wired):
    agent = _Agent()
    agent._turn_span = tracing.begin_turn_span(agent, "x")
    with pytest.raises(ValueError):
        try:
            raise ValueError("انقطع")
        except ValueError as exc:
            agent._turn_span.fail(exc)
            raise
        finally:
            agent._turn_span.finish()
    row = tracing.read_trace(wired, agent._turn_span.trace_id)[0]
    assert row["status"] == "error" and "ValueError" in row["attributes"]["error"]


def test_a_tool_span_nests_under_the_turn(wired):
    agent = _Agent()
    agent._turn_span = tracing.begin_turn_span(agent, "x")
    with tracing.tool_span(agent, "web_search", {"query": "طقس"}):
        pass
    agent._turn_span.finish()
    rows = tracing.read_trace(wired, agent._turn_span.trace_id)
    assert [row["name"] for row in rows] == ["turn", "tool.web_search"]
    assert rows[1]["parent_span_id"] == agent._turn_span.span_id
    assert rows[1]["attributes"]["args"] == '{"query": "طقس"}'


def test_a_tool_with_no_turn_records_nothing(wired):
    agent = _Agent()  # no _turn_span: nothing to nest under, so no stray root span
    with tracing.tool_span(agent, "web_search"):
        pass
    assert wired.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_tracing_is_off_unless_the_deployment_asks(monkeypatch):
    # A turn that writes to the state db is a side effect the rotation worker forbids.
    monkeypatch.delenv("HERMES_TRACING_SPANS", raising=False)
    assert tracing.enabled() is False
    assert tracing.default_conn() is None
    monkeypatch.setenv("HERMES_TRACING_SPANS", "1")
    assert tracing.enabled() is True


def test_a_broken_state_db_does_not_break_the_turn(monkeypatch):
    def explode():
        raise RuntimeError("db down")

    monkeypatch.setattr(tracing, "enabled", lambda: True)
    import gateway.state_db as unified

    monkeypatch.setattr(unified, "connect_state_db", explode)
    assert tracing.default_conn() is None


def test_the_dispatch_seam_records_a_tool_span(wired, monkeypatch):
    from contextlib import nullcontext

    from agent import tool_executor

    agent = _Agent()
    agent._tool_guardrails = type("G", (), {"before_call": lambda _self, _n, _a: type(
        "D", (), {"allows_execution": True})()})()
    agent.tool_progress_callback = None
    agent.clarify_callback = None
    agent._turn_span = tracing.begin_turn_span(agent, "x")

    monkeypatch.setattr(tool_executor, "_pre_tool_block", lambda _agent, _ref: (None, _ref.args))
    monkeypatch.setattr(tool_executor, "_begin_tool_execution", lambda *_a, **_k: None)
    monkeypatch.setattr(tool_executor, "_run_with_activity_heartbeat",
                        lambda _agent, _name, fn: fn())
    import tools.context as tool_context
    from tools.mcp import elicitation

    monkeypatch.setattr(tool_context, "bound_tool_progress", lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(elicitation, "bound_form_asker", lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(tool_executor, "collect_dispatch_facts", lambda: nullcontext(lambda: ()), raising=False)
    monkeypatch.setattr(tool_executor, "session_worktrees", types.SimpleNamespace(
        recording_nested_calls=lambda _agent: nullcontext()))
    import agent.terminal_approval_batch as tab

    monkeypatch.setattr(tab, "prepare_current_terminal", lambda _ref: None)

    ref = tool_executor._ToolCallRef(name="search", args={"q": "x"}, task_id="t", call_id="c", trace=[])
    state = tool_executor._ManagedToolResult(result=None, args={}, middleware_trace=[], blocked=False, dispatched=True)
    assert tool_executor._dispatch_authorized_once(
        agent, state, ref, execute=lambda args: "done", scope_block=None, display_index=None,
        begin_execution=None, authorization_gate=None) == "done"
    agent._turn_span.finish()
    rows = tracing.read_trace(wired, agent._turn_span.trace_id)
    assert [row["name"] for row in rows] == ["turn", "tool.search"]
    assert rows[1]["status"] == "ok"


def test_a_failing_tool_span_is_an_error_span(wired):
    agent = _Agent()
    agent._turn_span = tracing.begin_turn_span(agent, "x")
    with pytest.raises(RuntimeError):
        with tracing.tool_span(agent, "bash"):
            raise RuntimeError("timeout")
    agent._turn_span.finish()
    rows = tracing.read_trace(wired, agent._turn_span.trace_id)
    assert rows[1]["status"] == "error"


def test_a_span_whose_parent_is_outside_the_read_is_still_shown(conn):
    """Two spans can share a name; the tree must key on ids, not on the printed text."""
    with tracing.span(conn, "turn") as parent:
        with parent.child("tool.call"):
            pass
    orphan = tracing.span(conn, "tool.call", trace_id=parent.trace_id, parent_span_id="not-in-this-read")
    orphan.finish()
    rows = tracing.read_trace(conn, parent.trace_id)
    text = tracing.render_tree(rows)
    assert text.count("tool.call") == 2, text


def test_a_span_name_with_a_space_does_not_break_the_tree(conn):
    with tracing.span(conn, "turn") as parent:
        with parent.child("tool.web search"):
            pass
    text = tracing.render_tree(tracing.read_trace(conn, parent.trace_id))
    assert "tool.web search" in text
