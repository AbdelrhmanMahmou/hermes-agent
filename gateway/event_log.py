"""One table for everything that happened, so a question about the past is a query.

History today is spread over a WhatsApp message index, a per-session JSON file, a cron
ledger and a few task tables. None of them can answer "what did he ask me about last
Tuesday" without reading files, and a file is not a query.

This is a single append-only table with the columns every channel shares: when, where
(channel + conversation), who (user / agent / system), what kind of event, the text, and
a source id that makes a re-import a no-op. Nothing here interprets or summarises: it
stores what a channel already recorded.

The backfill reads what this deployment actually has - ``whatsapp_message_index`` - and
is idempotent, so it can run on every boot without duplicating a message.
"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Optional

AUTHORS = ("user", "agent", "system")
KINDS = ("message", "action", "note", "reminder")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    channel TEXT NOT NULL DEFAULT '',
    conversation_id TEXT NOT NULL DEFAULT '',
    author TEXT NOT NULL DEFAULT 'user',
    kind TEXT NOT NULL DEFAULT 'message',
    body TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    source_id TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL
);
"""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_at ON events(at DESC)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_conv ON events(channel, conversation_id, at DESC)")
    # Spans (gateway/tracing.py) live in this table too; their trace id is read out of meta_json.
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_trace ON events(json_extract(meta_json, '$.trace_id'))")
    conn.commit()


def record(
    conn: sqlite3.Connection,
    *,
    at: float,
    channel: str,
    conversation_id: str = "",
    author: str = "user",
    kind: str = "message",
    body: str = "",
    source_id: str,
    meta: Optional[dict[str, Any]] = None,
) -> bool:
    """Store one event. Returns False when this source id was already stored."""
    who = str(author or "user").strip().lower()
    what = str(kind or "message").strip().lower()
    if who not in AUTHORS:
        who = "user"
    if what not in KINDS:
        what = "message"
    cur = conn.execute(
        "INSERT OR IGNORE INTO events(at, channel, conversation_id, author, kind, body, meta_json,"
        " source_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (float(at or time.time()), str(channel or ""), str(conversation_id or ""), who, what,
         str(body or ""), json.dumps(meta or {}, ensure_ascii=False), str(source_id or ""), time.time()),
    )
    conn.commit()
    return bool(cur.rowcount)


def query(
    conn: sqlite3.Connection,
    *,
    channel: Optional[str] = None,
    conversation_id: Optional[str] = None,
    author: Optional[str] = None,
    kind: Optional[str] = None,
    since: Optional[float] = None,
    until: Optional[float] = None,
    text: Optional[str] = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Read events, newest first. Every filter is optional and they compose."""
    conn.row_factory = sqlite3.Row
    where: list[str] = []
    params: list[Any] = []
    if channel:
        where.append("channel = ?")
        params.append(channel)
    if conversation_id:
        where.append("conversation_id = ?")
        params.append(conversation_id)
    if author:
        where.append("author = ?")
        params.append(str(author).lower())
    if kind:
        where.append("kind = ?")
        params.append(str(kind).lower())
    if since is not None:
        where.append("at >= ?")
        params.append(float(since))
    if until is not None:
        where.append("at <= ?")
        params.append(float(until))
    if text:
        where.append("body LIKE ?")
        params.append(f"%{text}%")
    sql = "SELECT * FROM events"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY at DESC, id DESC LIMIT ?"
    params.append(max(1, min(500, int(limit))))
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    """Counts by channel and author, plus the covered window."""
    conn.row_factory = sqlite3.Row
    by_channel = {r[0]: int(r[1]) for r in conn.execute(
        "SELECT channel, COUNT(*) FROM events GROUP BY channel ORDER BY 2 DESC").fetchall()}
    by_author = {r[0]: int(r[1]) for r in conn.execute(
        "SELECT author, COUNT(*) FROM events GROUP BY author").fetchall()}
    window = conn.execute("SELECT MIN(at), MAX(at), COUNT(*) FROM events").fetchone()
    return {
        "total": int(window[2] or 0),
        "first": float(window[0]) if window[0] else None,
        "last": float(window[1]) if window[1] else None,
        "by_channel": by_channel,
        "by_author": by_author,
    }


def backfill_whatsapp(conn: sqlite3.Connection, *, channel: str = "whatsapp", limit: int = 200_000) -> int:
    """Copy the WhatsApp index into events. Idempotent: a message is imported once."""
    try:
        rows = conn.execute(
            "SELECT message_id, chat_id, role, content, created_at FROM whatsapp_message_index"
            " ORDER BY created_at LIMIT ?",
            (int(limit),),
        ).fetchall()
    except sqlite3.Error:
        return 0
    added = 0
    for message_id, chat_id, role, content, created_at in rows:
        author = "user" if str(role or "").lower() in ("user", "owner", "human") else "agent"
        if record(
            conn, at=float(created_at or 0), channel=channel, conversation_id=str(chat_id or ""),
            author=author, kind="message", body=str(content or ""),
            source_id=f"{channel}:{message_id}", meta={"role": role},
        ):
            added += 1
    return added


def backfill_sessions(conn: sqlite3.Connection, *, limit: int = 200_000) -> int:
    """Import every stored session transcript, whatever channel it came from.

    The sessions live in the same state database (``sessions`` + ``messages``), so one
    join covers WhatsApp, Telegram, the CLI and anything else a profile has run. A
    profile without those tables gets 0, and a second run adds nothing.
    """
    try:
        rows = conn.execute(
            "SELECT m.id, m.session_id, m.role, m.content, m.timestamp, s.source, s.chat_id"
            " FROM messages m LEFT JOIN sessions s ON s.id = m.session_id"
            " WHERE m.content IS NOT NULL AND m.content != ''"
            " ORDER BY m.timestamp LIMIT ?",
            (int(limit),),
        ).fetchall()
    except sqlite3.Error:
        return 0
    added = 0
    for message_id, session_id, role, content, timestamp, source, chat_id in rows:
        who = {"user": "user", "assistant": "agent", "system": "system"}.get(
            str(role or "").lower(), "system")
        if record(
            conn, at=float(timestamp or 0), channel=str(source or "session"),
            conversation_id=str(chat_id or session_id or ""), author=who, kind="message",
            body=str(content or ""), source_id=f"session:{message_id}",
            meta={"role": role, "session_id": session_id},
        ):
            added += 1
    return added


def _main(argv: Optional[list[str]] = None) -> int:
    import argparse
    from datetime import datetime

    from gateway.unified_db import connect_state_db

    ap = argparse.ArgumentParser(description="Query the unified event history (read-only).")
    ap.add_argument("--channel")
    ap.add_argument("--conversation")
    ap.add_argument("--author", choices=list(AUTHORS))
    ap.add_argument("--kind", choices=list(KINDS))
    ap.add_argument("--since", help="ISO date or datetime")
    ap.add_argument("--until", help="ISO date or datetime")
    ap.add_argument("--text", help="substring of the body")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--backfill-whatsapp", action="store_true")
    ap.add_argument("--backfill-sessions", action="store_true",
                    help="import every stored session transcript (all channels)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    def _ts(value: Optional[str]) -> Optional[float]:
        if not value:
            return None
        try:
            return datetime.fromisoformat(value).timestamp()
        except ValueError:
            return None

    with connect_state_db() as conn:
        ensure_schema(conn)
        if args.backfill_whatsapp:
            print(f"اتضاف {backfill_whatsapp(conn)} حدث")
            return 0
        if args.backfill_sessions:
            print(f"اتضاف {backfill_sessions(conn)} حدث من الجلسات")
            return 0
        if args.stats:
            data = stats(conn)
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else
                  f"أحداث: {data['total']} — قنوات: {data['by_channel']}")
            return 0
        rows = query(
            conn, channel=args.channel, conversation_id=args.conversation, author=args.author,
            kind=args.kind, since=_ts(args.since), until=_ts(args.until), text=args.text,
            limit=args.limit,
        )
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
            return 0
        for row in rows:
            stamp = datetime.fromtimestamp(row["at"]).strftime("%Y-%m-%d %H:%M")
            print(f"{stamp} [{row['channel']}] {row['author']}: {row['body'][:120]}")
        if not rows:
            print("مفيش أحداث مطابقة.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
