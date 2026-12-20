"""One list from three feeds, and every failure said out loud."""

from datetime import UTC, datetime

from freegames import aggregate
from freegames.http import SourceError
from freegames.model import AGGREGATOR_ONLY, KEEP, WEEKEND, Offer

NOW = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)


def _offer(store="Epic Games", title="1000xRESIST", kind=KEEP, url="https://store.epicgames.com/en-US/p/x", source="epic", **kw):
    return Offer(store=store, title=title, kind=kind, reason="store_says_keep", claim_url=url, source=source, **kw)


def _feeds(monkeypatch, epic_rows=(), steam_rows=(), gamerpower_rows=()):
    monkeypatch.setattr(
        aggregate,
        "SOURCES",
        (
            ("epic", lambda: list(epic_rows)),
            ("steam", lambda: list(steam_rows)),
            ("gamerpower", lambda: list(gamerpower_rows)),
        ),
    )
    monkeypatch.setattr(aggregate.steam, "discounts", lambda *a, **k: [])


def test_the_same_giveaway_from_two_feeds_is_listed_once(monkeypatch):
    _feeds(
        monkeypatch,
        epic_rows=[_offer(ends_at="2026-12-20T16:00:00.000Z")],
        gamerpower_rows=[
            _offer(
                url="https://www.gamerpower.com/open/1000xresist-epic-games-giveaway",
                source="gamerpower",
                worth="$19.99",
                ends_date="2026-12-20",
            )
        ],
    )
    report = aggregate.collect(now=NOW)
    assert len(report.offers) == 1
    only = report.offers[0]
    assert only.source == "epic"  # the store's own feed wins the duplicate
    assert only.claim_url.startswith("https://store.epicgames.com/")
    assert only.worth == "$19.99"  # and the missing fact is filled from the other feed
    assert only.ends_at == "2026-12-20T16:00:00.000Z"


def test_a_weekend_never_becomes_a_giveaway_by_merging(monkeypatch):
    _feeds(
        monkeypatch,
        steam_rows=[_offer(store="Steam", title="Vampire Party", kind=KEEP, url="https://store.steampowered.com/app/1/", source="steam")],
        gamerpower_rows=[
            _offer(
                store="Steam",
                title="Vampire Party",
                kind=WEEKEND,
                url="https://www.gamerpower.com/open/vampire-party-steam-giveaway",
                source="gamerpower",
            )
        ],
    )
    report = aggregate.collect(now=NOW)
    assert [offer.kind for offer in report.offers] == [WEEKEND]
    assert report.keep == ()


def test_a_feed_that_fails_is_named_and_the_others_survive(monkeypatch):
    def broken():
        raise SourceError("HTTP 503")

    monkeypatch.setattr(aggregate, "SOURCES", (("epic", lambda: [_offer()]), ("steam", broken), ("gamerpower", list)))
    monkeypatch.setattr(aggregate.steam, "discounts", lambda *a, **k: [])
    report = aggregate.collect(now=NOW)
    assert [result.name for result in report.missing] == ["steam"]
    assert report.missing[0].error == "HTTP 503"
    assert len(report.keep) == 1


def test_a_feed_that_crashes_does_not_take_the_list_with_it(monkeypatch):
    def buggy():
        raise ValueError("a bad payload")

    monkeypatch.setattr(aggregate, "SOURCES", (("epic", buggy), ("steam", lambda: [_offer(store="Steam", source="steam")]), ("gamerpower", list)))
    monkeypatch.setattr(aggregate.steam, "discounts", lambda *a, **k: [])
    report = aggregate.collect(now=NOW)
    assert report.missing[0].name == "epic"
    assert "ValueError" in (report.missing[0].error or "")
    assert len(report.keep) == 1


def test_an_aggregator_cannot_out_claim_the_store_it_aggregates(monkeypatch):
    _feeds(
        monkeypatch,
        epic_rows=[],  # Epic's own feed says nothing today
        gamerpower_rows=[
            _offer(
                title="Bunnyhop",
                url="https://store.epicgames.com/p/bunnyhop-a179fb",
                source="gamerpower",
                ends_date="2026-12-31",
            )
        ],
    )
    report = aggregate.collect(now=NOW)
    assert report.keep == ()
    assert report.unclear[0].reason == AGGREGATOR_ONLY


def test_a_store_with_nothing_today_is_reported(monkeypatch):
    _feeds(monkeypatch, epic_rows=[_offer()])
    report = aggregate.collect(now=NOW)
    silent = report.silent_stores()
    assert "GOG" in silent
    assert "Prime Gaming" in silent
    assert "Epic Games" not in silent


def test_a_store_the_aggregator_does_cover_is_listed_when_it_has_something(monkeypatch):
    _feeds(
        monkeypatch,
        gamerpower_rows=[
            _offer(store="GOG", title="Circle Empires", url="https://www.gog.com/en/game/circle_empires", source="gamerpower")
        ],
    )
    report = aggregate.collect(now=NOW)
    assert "GOG" not in report.silent_stores()
    assert report.store_counts()["GOG"] == 1


def test_an_offer_with_no_end_date_stays_unconfirmed(monkeypatch):
    _feeds(monkeypatch, gamerpower_rows=[_offer(store="Xbox", title="Bebok Invasion", url="https://www.xbox.com/x", source="gamerpower")])
    report = aggregate.collect(now=NOW)
    assert report.keep[0].ends_known is False
