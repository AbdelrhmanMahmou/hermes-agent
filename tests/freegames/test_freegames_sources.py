"""Each feed is read on its own terms, from the payload it really sends."""

import json
from pathlib import Path

from freegames import epic, gamerpower, steam
from freegames.model import (
    EPIC_FREE_GAME,
    KEEP,
    KEY_TASK,
    PRICE_ONLY,
    SAID_KEEP,
    STEAM_FREE_TO_KEEP,
    UNCLEAR,
    WEEKEND,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_epic_reads_only_the_promotion_running_now(monkeypatch):
    monkeypatch.setattr(epic, "get_json", lambda url, params=None: _fixture("epic_free_games.json"))
    rows = epic.offers()
    assert [row.title for row in rows] == ["1000xRESIST"]
    offer = rows[0]
    assert (offer.kind, offer.reason) == (KEEP, EPIC_FREE_GAME)
    assert offer.ends_at == "2026-12-20T16:00:00.000Z"
    assert offer.claim_url == "https://store.epicgames.com/en-US/p/1000xresist-fd0537"
    assert offer.worth is None  # Epic lists the giveaway at 0; the resale price comes from a feed


def test_epic_does_not_call_a_100_percent_discount_a_giveaway(monkeypatch):
    payload = {
        "data": {
            "Catalog": {
                "searchStore": {
                    "elements": [
                        {
                            "title": "Some Game",
                            "productSlug": "some-game-1234",
                            "price": {"totalPrice": {"originalPrice": 1999, "currencyCode": "USD"}},
                            "promotions": {
                                "promotionalOffers": [
                                    {"promotionalOffers": [{"endDate": "2026-12-22T16:00:00.000Z"}]}
                                ]
                            },
                        }
                    ]
                }
            }
        }
    }
    monkeypatch.setattr(epic, "get_json", lambda url, params=None: payload)
    offer = epic.offers()[0]
    assert offer.kind == UNCLEAR
    assert offer.reason == PRICE_ONLY


def test_steam_keeps_the_100_percent_off_items_only(monkeypatch):
    monkeypatch.setattr(steam, "get_json", lambda url, params=None: _fixture("steam_search.json"))
    monkeypatch.setattr(steam, "get_text", lambda url, params=None: (FIXTURES / "steam_app.html").read_text())
    rows = steam.offers()
    assert [row.title for row in rows] == ["Vampire Party"]
    assert rows[0].kind == KEEP
    assert rows[0].reason == STEAM_FREE_TO_KEEP
    assert rows[0].ends_date == "2026-12-20"
    assert rows[0].claim_url == "https://store.steampowered.com/app/5711280/"


def test_steam_reads_a_free_weekend_as_a_free_weekend(monkeypatch):
    monkeypatch.setattr(steam, "get_json", lambda url, params=None: _fixture("steam_search.json"))
    monkeypatch.setattr(
        steam,
        "get_text",
        lambda url, params=None: '<p class="game_purchase_discount_quantity">Free Weekend! Play for free until Dec 22.</p>',
    )
    assert steam.offers()[0].kind == WEEKEND


def test_steam_says_so_when_the_page_states_no_end(monkeypatch):
    monkeypatch.setattr(steam, "get_json", lambda url, params=None: _fixture("steam_search.json"))
    monkeypatch.setattr(steam, "get_text", lambda url, params=None: '<p class="game_purchase_discount_quantity">Free to keep!</p>')
    offer = steam.offers()[0]
    assert offer.kind == KEEP
    assert offer.ends_known is False


def test_steam_reports_a_search_that_returns_nothing(monkeypatch):
    import pytest

    from freegames.http import SourceError

    monkeypatch.setattr(steam, "get_json", lambda url, params=None: {"success": 1, "results_html": ""})
    with pytest.raises(SourceError):
        steam.offers()


def test_gamerpower_reads_the_store_from_the_title(monkeypatch):
    monkeypatch.setattr(gamerpower, "get_json", lambda url, params=None: _fixture("gamerpower.json"))
    monkeypatch.setattr(gamerpower, "resolve", lambda url, timeout=12: None)
    rows = {row.title: row for row in gamerpower.offers()}
    assert rows["Circle Empires"].store == "GOG"
    assert rows["Will Glow the Wisp"].store == "itch.io"
    assert rows["1000xRESIST"].store == "Epic Games"


def test_gamerpower_follows_the_redirect_to_the_store_page(monkeypatch):
    monkeypatch.setattr(gamerpower, "get_json", lambda url, params=None: _fixture("gamerpower.json"))
    monkeypatch.setattr(
        gamerpower,
        "resolve",
        lambda url, timeout=12: "https://www.gog.com/en/game/circle_empires",
    )
    rows = {row.title: row for row in gamerpower.offers()}
    assert rows["Circle Empires"].claim_url == "https://www.gog.com/en/game/circle_empires"
    assert rows["Circle Empires"].direct is True


def test_gamerpower_keeps_the_redirect_when_it_cannot_resolve(monkeypatch):
    monkeypatch.setattr(gamerpower, "get_json", lambda url, params=None: _fixture("gamerpower.json"))
    monkeypatch.setattr(gamerpower, "resolve", lambda url, timeout=12: None)
    rows = {row.title: row for row in gamerpower.offers()}
    assert rows["Circle Empires"].direct is False
    assert "gamerpower.com/open/" in rows["Circle Empires"].claim_url


def test_an_unstated_end_date_stays_unstated(monkeypatch):
    monkeypatch.setattr(gamerpower, "get_json", lambda url, params=None: _fixture("gamerpower.json"))
    monkeypatch.setattr(gamerpower, "resolve", lambda url, timeout=12: None)
    rows = {row.title: row for row in gamerpower.offers()}
    assert rows["Mysterious House"].ends_known is False
    assert rows["Circle Empires"].ends_date == "2026-12-21"


def test_a_key_handout_is_not_a_store_giveaway(monkeypatch):
    monkeypatch.setattr(gamerpower, "get_json", lambda url, params=None: _fixture("gamerpower.json"))
    monkeypatch.setattr(gamerpower, "resolve", lambda url, timeout=12: None)
    rows = {row.title: row for row in gamerpower.offers()}
    assert rows["Dwarven Realms"].kind == UNCLEAR
    assert rows["Dwarven Realms"].reason == KEY_TASK


def test_a_keep_claim_in_the_description_is_read(monkeypatch):
    monkeypatch.setattr(gamerpower, "get_json", lambda url, params=None: _fixture("gamerpower.json"))
    monkeypatch.setattr(gamerpower, "resolve", lambda url, timeout=12: None)
    rows = {row.title: row for row in gamerpower.offers()}
    assert rows["Circle Empires"].kind == KEEP
    assert rows["Circle Empires"].reason == SAID_KEEP
