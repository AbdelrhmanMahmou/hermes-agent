"""Spans for the work a turn actually does, stored where the history already lives.

The event log answers "what happened" as a list of messages. It cannot answer the two
questions that come next: where did this turn spend its time, and what did the child work
underneath it do. Both need a span - a start, an end, a name, a parent, and the attributes
that make it identifiable later.

Spans go into the same ``events`` table, as ``kind='action'``, with the span fields in
``meta_json``:

    trace_id, span_id, parent_span_id, name, started_at, ended_at, duration_ms,
    status ("ok" / "error"), attributes {...}

Keeping one table is deliberate: a trace and the messages around it are the same story, and
a second store would have to be joined back to the first to read it. ``source_id`` is
``span:<trace>:<span>``, so re-recording a span is a no-op and a retry cannot double a
trace.

Two rules, both about not making things worse:

* a span never fails the work it wraps - a broken database, a closed connection or a full
  disk loses the span and nothing else;
* an exception inside a span is recorded as ``status="error"`` with its type and message,
  and then re-raised. Tracing observes; it does not swallow.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from typing import Any, Iterator, Optional

from gateway import event_log

logger = logging.getLogger(__name__)

SPAN_KIND = "action"
_MAX_ATTRIBUTE_CHARS = 500


def new_trace_id() -> str:
    """16 hex characters: enough to be unique per turn, short enough to say out loud."""
    return os.urandom(8).hex()


def new_span_id() -> str:
    return os.urandom(8).hex()


def _short(value: Any) -> Any:
    """Attributes are for reading, not for storing a whole document."""
    if isinstance(value, str) and len(value) > _MAX_ATTRIBUTE_CHARS:
        return value[:_MAX_ATTRIBUTE_CHARS - 1] + "…"
    return value


class Span:
    """One unit of work. Use it as a context manager; it records on the way out."""

    def __init__(self, conn: Optional[sqlite3.Connection], name: str, *,
                 trace_id: Optional[str] = None, parent_span_id: Optional[str] = None,
                 attributes: Optional[dict[str, Any]] = None, channel: str = "",
                 conversation_id: str = "", via_state_db: bool = False) -> None:
        self.conn = conn
        self.name = str(name or "span")
        self.trace_id = trace_id or new_trace_id()
        self.span_id = new_span_id()
        self.parent_span_id = parent_span_id
        self.attributes: dict[str, Any] = {k: _short(v) for k, v in (attributes or {}).items()}
        self.channel = channel
        self.conversation_id = conversation_id
        # A span with no connection of its own can record through the state database, opening and
        # closing one per span: holding a connection open per thread leaked a file handle per
        # worker (and a rotation test caught it). Off unless the caller asks.
        self.via_state_db = bool(via_state_db)
        self.started_at = time.time()
        self.ended_at: Optional[float] = None
        self.status = "ok"
        self.error = ""

    def __enter__(self) -> Span:
        return self

    def __exit__(self, exc_type, exc, _tb) -> bool:
        if exc_type is not None:
            self.status = "error"
            self.error = f"{exc_type.__name__}: {exc}"
            self.attributes["error"] = _short(self.error)
        self.finish()
        return False  # the exception keeps travelling: tracing observes, it does not swallow

    def fail(self, exc: BaseException) -> None:
        """Mark the span failed. Called from an ``except`` before the exception is re-raised."""
        self.status = "error"
        self.error = f"{type(exc).__name__}: {exc}"
        self.attributes["error"] = _short(self.error)

    def finish(self) -> bool:
        """Record the span. Returns whether it was stored; never raises."""
        if self.ended_at is None:
            self.ended_at = time.time()
        if self.conn is not None:
            return record(self.conn, self)
        if self.via_state_db:
            return _record_via_state_db(self)
        return False

    def child(self, name: str, **attributes: Any) -> Span:
        """A span under this one, in the same trace."""
        return Span(self.conn, name, trace_id=self.trace_id, parent_span_id=self.span_id,
                    attributes=attributes, channel=self.channel,
                    conversation_id=self.conversation_id)

    def to_meta(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_ms": round(((self.ended_at or self.started_at) - self.started_at) * 1000, 3),
            "status": self.status,
            "attributes": self.attributes,
        }


def record(conn: Optional[sqlite3.Connection], span: Span) -> bool:
    if conn is None:
        return False
    try:
        return event_log.record(
            conn, at=span.started_at, channel=span.channel,
            conversation_id=span.conversation_id, author="system", kind=SPAN_KIND,
            body=span.name, source_id=f"span:{span.trace_id}:{span.span_id}",
            meta=span.to_meta(),
        )
    except sqlite3.Error as exc:
        logger.debug("span not recorded (%s): %s", span.name, exc)
        return False


# ── the live seams: one span per turn, one per tool call ────────────────────

_ENV_SWITCH = "HERMES_TRACING_SPANS"
# Connections this module opened, by id: only those are closed again, so a caller that
# hands in its own connection keeps it.
_OWNED: set[int] = set()
_SCHEMA_READY: set[str] = set()
_OWNED_LOCK = threading.Lock()


def enabled() -> bool:
    """Spans are recorded only when the deployment asks for them.

    Off by default because a turn that writes to the state database is a side effect other
    code guards against: the rotation worker's test asserts its turn opens no sqlite
    connection at all, and a span write would break that invariant for every deployment to
    get a trace. ``HERMES_TRACING_SPANS=1`` turns it on.
    """
    return str(os.environ.get(_ENV_SWITCH, "0")).strip().lower() in ("1", "true", "yes", "on")


def default_conn() -> Optional[sqlite3.Connection]:
    """A connection to the state database for one span's write.

    Opened and closed per span rather than cached per thread: a cached connection held a file
    handle for the life of a worker thread, which a rotation test caught as a leak. The schema
    is ensured once per database file, so the per-span cost is an open and one insert.

    Never raises: a span is worth less than the turn it sits in.
    """
    if not enabled():
        return None
    try:
        from gateway import event_log
        from gateway.state_db import connect_state_db, state_db_path

        conn = connect_state_db()
        key = str(state_db_path())
        if key not in _SCHEMA_READY:
            event_log.ensure_schema(conn)
            _SCHEMA_READY.add(key)
        with _OWNED_LOCK:
            _OWNED.add(id(conn))
        return conn
    except Exception as exc:  # a tracing backend must never be able to fail a turn
        logger.debug("tracing connection unavailable: %s", exc)
        return None


def _close_if_owned(conn: sqlite3.Connection) -> None:
    with _OWNED_LOCK:
        owned = id(conn) in _OWNED
        _OWNED.discard(id(conn))
    if not owned:
        return
    try:
        conn.close()
    except sqlite3.Error as exc:
        logger.debug("tracing connection not closed: %s", exc)


def _record_via_state_db(span: Span) -> bool:
    conn = default_conn()
    if conn is None:
        return False
    try:
        return record(conn, span)
    finally:
        _close_if_owned(conn)


def begin_turn_span(agent: Any, user_message: Any = "") -> Span:
    """The span one turn runs inside. Attached to the agent so its tools can nest under it."""
    attributes = {
        "model": str(getattr(agent, "model", "") or ""),
        "session_id": str(getattr(agent, "session_id", "") or ""),
        "subagent": bool(getattr(agent, "_parent_session_id", None)),
        "chars": len(str(user_message or "")),
    }
    return Span(None, "turn", attributes=attributes, via_state_db=True)


def tool_span(agent: Any, name: str, args: Any = None) -> Span:
    """A span for one tool call, under the turn's span.

    The parent is read off the agent rather than a context variable because tools run on
    worker threads, and a context variable does not cross a thread. With no turn span there
    is nothing to nest under, so nothing is recorded: a stray root span per tool call would
    make the trace look busier and tell you less.
    """
    parent = getattr(agent, "_turn_span", None)
    if parent is None:
        return Span(None, f"tool.{name}")
    attributes = {"tool": str(name or "")}
    if args is not None:
        try:
            attributes["args"] = _short(json.dumps(args, ensure_ascii=False, sort_keys=True, default=str))
        except (TypeError, ValueError):
            attributes["args"] = _short(str(args))
    return Span(None, f"tool.{name}", trace_id=parent.trace_id,
                parent_span_id=parent.span_id, attributes=attributes, via_state_db=True)


_SPAN_FIELDS = ("trace_id", "parent_span_id", "channel", "conversation_id")


def span(conn: Optional[sqlite3.Connection], name: str, **kwargs: Any) -> Span:
    """``with tracing.span(conn, "turn", channel="whatsapp", tools=2) as s: ...``

    The named fields shape the span; anything else is an attribute, because a caller
    spelling out ``prompt=...`` means it wants to read that back later.
    """
    fields = {key: kwargs.pop(key) for key in list(kwargs) if key in _SPAN_FIELDS}
    attributes = dict(kwargs.pop("attributes", None) or {})
    attributes.update(kwargs)
    return Span(conn, name, attributes=attributes, **fields)


def _meta(row: dict[str, Any]) -> dict[str, Any]:
    try:
        meta = json.loads(row.get("meta_json") or "{}")
    except ValueError:
        return {}
    return meta if isinstance(meta, dict) else {}


def read_trace(conn: sqlite3.Connection, trace_id: str) -> list[dict[str, Any]]:
    """Every span of one trace, in the order the work started."""
    if not trace_id:
        return []
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT * FROM events WHERE kind = ? AND json_extract(meta_json, '$.trace_id') = ?"
            " ORDER BY at ASC, id ASC", (SPAN_KIND, str(trace_id)),
        ).fetchall()
    except sqlite3.Error as exc:
        logger.debug("trace read failed: %s", exc)
        return []
    out = []
    for row in rows:
        item = dict(row)
        item.update(_meta(item))
        out.append(item)
    return out


def render_tree(rows: list[dict[str, Any]]) -> str:
    """A trace as indented lines: the shape of the work, not just a list of spans."""
    children: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        children.setdefault(str(row.get("parent_span_id") or ""), []).append(row)
    lines: list[str] = []
    drawn: set[str] = set()

    def line_for(row: dict[str, Any], depth: int) -> str:
        duration = row.get("duration_ms") or 0
        status = "" if row.get("status") == "ok" else f" [{row.get('status')}]"
        return f"{'  ' * depth}{row.get('name')} {duration:.0f}ms{status}"

    def walk(parent: str, depth: int) -> None:
        for row in children.get(parent, []):
            span_id = str(row.get("span_id") or "")
            drawn.add(span_id)
            lines.append(line_for(row, depth))
            walk(span_id, depth + 1)

    walk("", 0)
    # A span whose parent is outside this read still has to appear. Keyed on the span id, not
    # on the printed text: two spans can share a name, and a name can contain a space.
    for row in rows:
        if str(row.get("span_id") or "") not in drawn:
            lines.append(line_for(row, 0))
    return "\n".join(lines)


def slowest(conn: sqlite3.Connection, *, since: Optional[float] = None, limit: int = 10) -> list[dict[str, Any]]:
    """The spans that took longest, newest window first - where the time actually goes."""
    conn.row_factory = sqlite3.Row
    sql = "SELECT * FROM events WHERE kind = ?"
    params: list[Any] = [SPAN_KIND]
    if since is not None:
        sql += " AND at >= ?"
        params.append(float(since))
    sql += " ORDER BY json_extract(meta_json, '$.duration_ms') DESC LIMIT ?"
    params.append(max(1, min(100, int(limit))))
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error as exc:
        logger.debug("slowest-span read failed: %s", exc)
        return []
    out = []
    for row in rows:
        item = dict(row)
        item.update(_meta(item))
        out.append(item)
    return out


def _main(argv: Optional[list[str]] = None) -> int:
    import argparse
    from datetime import datetime

    from gateway.state_db import connect_state_db

    ap = argparse.ArgumentParser(description="Read recorded spans (read-only).")
    ap.add_argument("--trace", help="trace id to print as a tree")
    ap.add_argument("--slowest", action="store_true", help="the slowest spans")
    ap.add_argument("--since", help="ISO date or datetime lower bound")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    since = None
    if args.since:
        try:
            since = datetime.fromisoformat(args.since).timestamp()
        except ValueError:
            since = None
    with connect_state_db() as conn:
        event_log.ensure_schema(conn)
        if args.trace:
            rows = read_trace(conn, args.trace)
            if args.json:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
            elif rows:
                print(render_tree(rows))
            else:
                print("مفيش spans بالـ trace ده.")
            return 0 if rows else 1
        rows = slowest(conn, since=since, limit=args.limit)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        for row in rows:
            stamp = datetime.fromtimestamp(row["at"]).strftime("%Y-%m-%d %H:%M")
            print(f"{stamp} {row.get('name')}: {row.get('duration_ms', 0):.0f}ms"
                  f"{'' if row.get('status') == 'ok' else ' [' + str(row.get('status')) + ']'}")
        if not rows:
            print("مفيش spans متسجلة.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
