"""One person's file: their schedule, the setting they had before, and what was already sent."""

import json
from datetime import UTC, datetime

from briefing import store as store_mod
from briefing.model import Item

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _legacy_file(root, key, *, enabled=True, time="07:00"):
    path = root / key / "utility"
    path.mkdir(parents=True)
    (path / store_mod.LEGACY_FILE_NAME).write_text(json.dumps({
        "version": 1,
        "daily": {
            "enabled": enabled,
            "time": time,
            "timezone": "Africa/Cairo",
            "language": "ar",
            "route": {"platform": "telegram", "chat_id": key},
            "last_sent_day": None,
        },
    }))
    return path


def test_a_free_games_setting_from_before_the_brief_is_honoured_as_a_schedule(tmp_path):
    _legacy_file(tmp_path, "telegram-42")
    found = store_mod.stores(tmp_path)
    assert len(found) == 1
    current = store_mod.legacy(found[0])
    assert current["enabled"] is True
    assert current["mode"] == "fixed"
    assert current["time"] == "07:00"
    assert current["sources"] == ["free_games"]
    assert current["legacy"] is True


def test_a_switched_off_legacy_setting_is_not_a_schedule(tmp_path):
    _legacy_file(tmp_path, "telegram-42", enabled=False)
    assert store_mod.legacy(store_mod.stores(tmp_path)[0]) is None


def test_a_brief_that_has_its_own_schedule_does_not_use_the_old_one(tmp_path):
    path = _legacy_file(tmp_path, "telegram-42")
    (path / store_mod.FILE_NAME).write_text(json.dumps({"version": 1, "schedule": {"enabled": True, "mode": "window"}}))
    from briefing.engine import effective

    current, origin = effective(store_mod.stores(tmp_path)[0].load(), store_mod.legacy(store_mod.stores(tmp_path)[0]))
    assert origin == "brief"
    assert current["mode"] == "window"


def test_stamping_the_old_setting_stops_it_sending_a_second_copy(tmp_path):
    path = _legacy_file(tmp_path, "telegram-42")
    store_mod.stamp_legacy(store_mod.stores(tmp_path)[0], "2026-12-20", NOW)
    daily = json.loads((path / store_mod.LEGACY_FILE_NAME).read_text())["daily"]
    assert daily["last_sent_day"] == "2026-12-20"
    assert daily["last_sent_at"] == NOW.isoformat()


def test_what_was_sent_is_remembered_so_tomorrow_recognises_it(tmp_path):
    data = store_mod.empty()
    item = Item(source="free_games", key="epic:x", title="X", tags=("Epic Games",))
    store_mod.remember(data, [item], NOW, "session-1")
    store_mod.remember(data, [item], NOW, "session-1")
    assert data["history"][item.key]["sent"] == 2
    assert store_mod.history_from(data["log"])[item.key]["sent"] == 2
    assert data["log"][-1]["items"][0]["title"] == "X"


def test_an_unreadable_file_is_treated_as_empty_not_as_a_crash(tmp_path):
    path = tmp_path / "telegram-42" / "utility"
    path.mkdir(parents=True)
    (path / store_mod.FILE_NAME).write_text("{not json")
    data = store_mod.BriefStore(path / store_mod.FILE_NAME).load()
    assert data["schedule"] is None and data["interest"] == {}
