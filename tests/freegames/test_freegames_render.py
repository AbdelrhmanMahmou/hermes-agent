"""The digest leads with what he keeps, and never invents a date or a store's silence."""

from datetime import UTC, datetime

from freegames.aggregate import Report
from freegames.model import (
    AGGREGATOR_ONLY,
    KEEP,
    SAID_KEEP,
    SAID_WEEKEND,
    WEEKEND,
    Offer,
    SourceResult,
)
from freegames.render import render_report

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _report(offers=(), sources=(), discounts=()):
    return Report(offers=tuple(offers), sources=tuple(sources), discounts=tuple(discounts), generated_at=NOW)


def test_keep_comes_before_the_unconfirmed_and_the_weekend():
    report = _report(
        offers=[
            Offer("Steam", "Free Weekend Thing", WEEKEND, SAID_WEEKEND, "https://store.steampowered.com/app/2/", "steam"),
            Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://store.epicgames.com/en-US/p/x", "epic", ends_at="2026-12-20T16:00:00.000Z"),
            Offer("GOG", "Circle Empires", "unclear", AGGREGATOR_ONLY, "https://www.gog.com/en/game/circle_empires", "gamerpower"),
        ],
        sources=[SourceResult("epic", True, 1), SourceResult("steam", True, 1), SourceResult("gamerpower", True, 1)],
    )
    text = render_report(report, language="ar", zone="Africa/Cairo", now=NOW)
    assert text.index("تفضل في مكتبتك") < text.index("مش مؤكد") < text.index("فري ويكند")


def test_a_keep_entry_carries_its_link_and_its_last_day():
    report = _report(
        offers=[Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://store.epicgames.com/en-US/p/x", "epic", ends_at="2026-12-20T16:00:00.000Z")],
        sources=[SourceResult("epic", True, 1)],
    )
    text = render_report(report, language="ar", zone="Africa/Cairo", now=NOW)
    assert "https://store.epicgames.com/en-US/p/x" in text
    assert "النهاردة 6:00 م" in text


def test_an_offer_the_source_left_undated_says_so():
    report = _report(
        offers=[Offer("Xbox", "Bebok Invasion", KEEP, SAID_KEEP, "https://www.xbox.com/x", "gamerpower")],
        sources=[SourceResult("gamerpower", True, 1)],
    )
    text = render_report(report, language="ar", zone="Africa/Cairo", now=NOW)
    assert "المصدر مش قال آخر يوم" in text


def test_an_unconfirmed_entry_shows_why_it_is_unconfirmed():
    report = _report(
        offers=[Offer("Epic Games", "Bunnyhop", "unclear", AGGREGATOR_ONLY, "https://store.epicgames.com/p/bunnyhop", "gamerpower")],
        sources=[SourceResult("epic", True, 0)],
    )
    text = render_report(report, language="ar", zone="Africa/Cairo", now=NOW)
    assert "المتجر نفسه مش بيأكدها" in text


def test_a_missing_source_is_named_in_the_message():
    report = _report(
        offers=[],
        sources=[SourceResult("epic", True, 0), SourceResult("steam", False, 0, "HTTP 503"), SourceResult("gamerpower", True, 3)],
    )
    text = render_report(report, language="ar", zone="Africa/Cairo", now=NOW)
    assert "مصادر مش راجعة" in text
    assert "steam: HTTP 503" in text


def test_an_empty_day_still_answers():
    report = _report(offers=[], sources=[SourceResult("epic", True, 0), SourceResult("steam", True, 0), SourceResult("gamerpower", True, 0)])
    text = render_report(report, language="ar", zone="Africa/Cairo", now=NOW)
    assert "مفيش ألعاب مجانية للاحتفاظ دلوقتي" in text


def test_english_reads_as_english():
    report = _report(
        offers=[Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://store.epicgames.com/en-US/p/x", "epic", ends_at="2026-12-20T16:00:00.000Z")],
        sources=[SourceResult("epic", True, 1)],
    )
    text = render_report(report, language="en", zone="Africa/Cairo", now=NOW)
    assert "Free games to keep" in text
    assert "Yours to keep" in text
