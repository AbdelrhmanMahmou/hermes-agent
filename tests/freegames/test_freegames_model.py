"""The kind of free is the whole point: a free weekend is not a giveaway."""

from freegames.model import (
    KEEP,
    PRICE_ONLY,
    SAID_KEEP,
    SAID_TRIAL,
    SAID_WEEKEND,
    SOURCE_SILENT,
    TRIAL,
    UNCLEAR,
    WEEKEND,
    Offer,
    classify,
)


def test_a_store_that_says_keep_is_keep():
    kind, reason = classify("Bunnyhop is free to keep on the Epic Games Store until December 31.")
    assert (kind, reason) == (KEEP, SAID_KEEP)


def test_a_free_weekend_is_not_a_giveaway():
    assert classify("Free Weekend - play for free until Sunday") == (WEEKEND, SAID_WEEKEND)


def test_a_weekend_wins_over_a_keep_phrase_in_the_same_text():
    # The store's page often carries both a review quote and the notice; the cautious reading wins.
    text = "Free to keep when you get it before Dec 20. Some limitations apply. Free weekend only."
    assert classify(text)[0] == WEEKEND


def test_a_trial_is_not_a_giveaway():
    assert classify("Free trial for 7 days, then the full price") == (TRIAL, SAID_TRIAL)


def test_silence_is_not_a_promise():
    assert classify("") == (UNCLEAR, SOURCE_SILENT)
    assert classify("A lovely little platformer about bouncing.") == (UNCLEAR, PRICE_ONLY)


def test_the_same_steam_app_under_two_urls_is_one_offer():
    short = Offer("Steam", "Vampire Party", KEEP, SAID_KEEP, "https://store.steampowered.com/app/5711280/", "steam")
    long = Offer(
        "Steam",
        "Vampire Party",
        KEEP,
        SAID_KEEP,
        "https://store.steampowered.com/app/5711280/Vampire_Party/?snr=1_7",
        "steam",
    )
    assert short.url_key == long.url_key


def test_an_aggregator_link_is_keyed_on_the_game_not_the_redirect():
    direct = Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://store.epicgames.com/en-US/p/1000xresist-fd0537", "epic")
    redirect = Offer(
        "Epic Games",
        "1000xRESIST",
        KEEP,
        SAID_KEEP,
        "https://www.gamerpower.com/open/1000xresist-epic-games-giveaway",
        "gamerpower",
    )
    assert redirect.url_key == redirect.name_key
    assert direct.name_key == redirect.name_key


def test_an_end_date_is_known_only_when_the_source_stated_one():
    assert Offer("Xbox", "Bebok Invasion", KEEP, SAID_KEEP, "https://x/1", "gamerpower").ends_known is False
    assert Offer(
        "Epic Games", "1000xRESIST", KEEP, SAID_KEEP, "https://x/2", "epic", ends_at="2026-12-20T16:00:00.000Z"
    ).ends_known is True
