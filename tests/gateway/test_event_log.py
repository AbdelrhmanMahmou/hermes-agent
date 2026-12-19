"""The unified history: one table, idempotent import, filters that compose."""

from __future__ import annotations

import sqlite3

import pytest

from gateway import event_log as el

T0 = 1_800_000_000.0
HOUR = 3600.0


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    el.ensure_schema(c)
    return c


def test_recording_twice_with_one_source_id_stores_once(conn):
    assert el.record(conn, at=T0, channel="whatsapp", source_id="wamid-1", body="اهلا") is True
    assert el.record(conn, at=T0, channel="whatsapp", source_id="wamid-1", body="اهلا") is False
    assert el.stats(conn)["total"] == 1


def test_filters_compose(conn):
    el.record(conn, at=T0, channel="whatsapp", conversation_id="c1", author="user", source_id="a", body="اعمل تقرير")
    el.record(conn, at=T0 + HOUR, channel="whatsapp", conversation_id="c2", author="agent", source_id="b", body="تم")
    el.record(conn, at=T0 + 2 * HOUR, channel="telegram", conversation_id="c3", author="user", source_id="c", body="التقرير جاهز؟")

    assert [r["source_id"] for r in el.query(conn, channel="whatsapp")] == ["b", "a"]
    assert [r["source_id"] for r in el.query(conn, author="user")] == ["c", "a"]
    assert [r["source_id"] for r in el.query(conn, conversation_id="c1")] == ["a"]
    assert [r["source_id"] for r in el.query(conn, text="تقرير")] == ["c", "a"]
    assert [r["source_id"] for r in el.query(conn, since=T0 + HOUR)] == ["c", "b"]


def test_the_newest_event_comes_first(conn):
    el.record(conn, at=T0, channel="x", source_id="old", body="1")
    el.record(conn, at=T0 + 5, channel="x", source_id="new", body="2")
    assert [r["source_id"] for r in el.query(conn, channel="x")] == ["new", "old"]


def test_an_unknown_author_or_kind_falls_back_instead_of_failing(conn):
    el.record(conn, at=T0, channel="x", source_id="z", author="robot", kind="telepathy")
    row = el.query(conn, channel="x")[0]
    assert row["author"] == "user" and row["kind"] == "message"


def test_stats_counts_by_channel_and_author(conn):
    el.record(conn, at=T0, channel="whatsapp", author="user", source_id="a")
    el.record(conn, at=T0, channel="whatsapp", author="agent", source_id="b")
    el.record(conn, at=T0 + 1, channel="telegram", author="user", source_id="c")
    stats = el.stats(conn)
    assert stats["total"] == 3
    assert stats["by_channel"] == {"whatsapp": 2, "telegram": 1}
    assert stats["by_author"] == {"user": 2, "agent": 1}


def test_backfill_from_the_whatsapp_index_is_idempotent(conn):
    conn.execute(
        "CREATE TABLE whatsapp_message_index (message_id TEXT PRIMARY KEY, chat_id TEXT,"
        " role TEXT, content TEXT, created_at REAL)"
    )
    conn.executemany(
        "INSERT INTO whatsapp_message_index VALUES (?, ?, ?, ?, ?)",
        [("m1", "c1", "user", "اعمل تقرير", T0), ("m2", "c1", "assistant", "تم", T0 + 60)],
    )
    conn.commit()
    assert el.backfill_whatsapp(conn) == 2
    assert el.backfill_whatsapp(conn) == 0  # nothing new the second time
    rows = el.query(conn, channel="whatsapp")
    assert {r["author"] for r in rows} == {"user", "agent"}
    assert rows[0]["source_id"] == "whatsapp:m2"


def test_backfill_without_the_index_table_is_not_an_error(conn):
    assert el.backfill_whatsapp(conn) == 0


def test_backfill_sessions_covers_every_channel_in_one_pass(conn):
    conn.executescript(
        """
        CREATE TABLE sessions (id TEXT PRIMARY KEY, source TEXT, chat_id TEXT);
        CREATE TABLE messages (id INTEGER PRIMARY KEY, session_id TEXT, role TEXT,
                               content TEXT, timestamp REAL);
        """
    )
    conn.executemany("INSERT INTO sessions VALUES (?, ?, ?)",
                     [("s1", "whatsapp", "c1"), ("s2", "telegram", "c2")])
    conn.executemany(
        "INSERT INTO messages VALUES (?, ?, ?, ?, ?)",
        [(1, "s1", "user", "اعمل تقرير", T0), (2, "s1", "assistant", "تم", T0 + 10),
         (3, "s2", "user", "ابعتلي الملف", T0 + 20)],
    )
    conn.commit()
    assert el.backfill_sessions(conn) == 3
    assert el.backfill_sessions(conn) == 0  # idempotent
    assert el.stats(conn)["by_channel"] == {"whatsapp": 2, "telegram": 1}
    assert [r["author"] for r in el.query(conn, channel="whatsapp")] == ["agent", "user"]


def test_backfill_sessions_without_the_tables_is_not_an_error(conn):
    assert el.backfill_sessions(conn) == 0
