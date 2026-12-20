"""A source is a declaration: declaring one is all it takes for the brief to carry it."""

from datetime import UTC, datetime

import pytest

from briefing import sources
from briefing.model import Item, SourceFeed
from briefing.source_freegames import GROUPS as GAME_GROUPS
from briefing.source_freegames import fetch as free_games_feed
from briefing.source_rss import parse
from freegames.model import KEEP, SAID_KEEP, TRIAL, UNCLEAR, WEEKEND, Offer, SourceResult

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _declared(name, items=(), order=100):
    return sources.register(
        sources.SourceSpec(
            name=name,
            label={"ar": name, "en": name},
            fetch=lambda: SourceFeed(items=tuple(items)),
            render_line=lambda item, ctx: f"• {item.title}",
            order=order,
        )
    )


def test_the_shipped_sources_are_declared_and_free_games_prints_first():
    assert {"free_games", "jobs", "hn"} <= set(sources.names())
    assert sources.get("free_games").order < sources.get("jobs").order < sources.get("hn").order


def test_a_new_source_is_one_declaration_and_no_new_tool():
    spec = _declared("test_source", [Item(source="test_source", key="k", title="A thing")], order=5)
    assert sources.get("test_source") is spec
    assert "test_source" in sources.names()


def test_a_source_that_fails_is_named_instead_of_taking_the_brief_down():
    from briefing.engine import feeds_for

    def broken(spec):
        raise RuntimeError("feed exploded")

    feeds = feeds_for(["free_games"], fetch_fn=broken)
    assert feeds["free_games"].ok is False
    assert "feed exploded" in feeds["free_games"].error


def test_a_free_game_keeps_its_group_and_its_store_link(monkeypatch):
    from freegames.aggregate import Report

    offer = Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP,
                  "https://store.epicgames.com/en-US/p/1000xresist-fd0537", "epic",
                  ends_at="2026-12-20T16:00:00.000Z", worth="$19.99")
    weekend = Offer("Steam", "Vampire Party", WEEKEND, "store_says_weekend",
                    "https://store.steampowered.com/app/5711280/", "steam")
    unclear = Offer("GOG", "Circle Empires", UNCLEAR, "price_only", "https://www.gog.com/en/game/circle_empires", "gamerpower")
    trial = Offer("Xbox", "Demo", TRIAL, "store_says_trial", "https://xbox.example/demo", "gamerpower")
    report = Report(offers=(offer, weekend, unclear, trial), sources=(SourceResult("epic", True, 1),),
                    discounts=(), generated_at=NOW)
    monkeypatch.setattr("briefing.source_freegames.collect", lambda: report)

    feed = free_games_feed()
    groups = {item.title: item.group for item in feed.items}
    assert groups == {
        "1000xRESIST": "keep",
        "Vampire Party": "excluded",
        "Circle Empires": "unclear",
        "Demo": "excluded",
    }
    assert {item.title: item.url for item in feed.items}["1000xRESIST"].startswith("https://store.epicgames.com/")
    assert GAME_GROUPS["keep"]["ar"].startswith("✅")


def test_a_free_game_line_is_the_digest_line(monkeypatch):
    from briefing.model import RenderCtx
    from freegames.aggregate import Report

    offer = Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://store.epicgames.com/p/x", "epic",
                  ends_date="2026-12-20")
    report = Report(offers=(offer,), sources=(SourceResult("epic", True, 1),), discounts=(), generated_at=NOW)
    monkeypatch.setattr("briefing.source_freegames.collect", lambda: report)
    feed = free_games_feed()
    line = sources.get("free_games").render_line(feed.items[0], RenderCtx(language="ar", zone_name="Africa/Cairo", now=NOW))
    assert "1000xRESIST - Epic Games" in line
    assert "آخر يوم: النهاردة" in line
    assert "https://store.epicgames.com/p/x" in line


def test_an_rss_feed_is_read_and_weighted_by_freshness():
    document = """<rss><channel>
      <item><title>Fresh story</title><link>https://a.example/1</link><pubDate>Sun, 20 Dec 2026 08:00:00 GMT</pubDate></item>
      <item><title>Old story</title><link>https://a.example/2</link><pubDate>Mon, 01 Dec 2025 08:00:00 GMT</pubDate></item>
    </channel></rss>"""
    items = parse(document, source="hn", now=NOW)
    assert [item.title for item in items] == ["Fresh story", "Old story"]
    assert items[0].weight > items[1].weight


def test_an_atom_feed_is_read_too():
    document = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <title>Atom one</title><link href="https://b.example/x"/><updated>2026-12-20T09:00:00Z</updated>
    </entry></feed>"""
    items = parse(document, source="hn", now=NOW)
    assert [(item.title, item.url) for item in items] == [("Atom one", "https://b.example/x")]


def test_what_is_not_a_feed_is_an_error_not_an_exception():
    with pytest.raises(ValueError):
        parse("<html><body>not a feed", source="hn", now=NOW)
