"""The hand-off from awareness: a decided schedule is stored exactly, an incomplete one is refused."""

from datetime import UTC, datetime

import pytest

from gateway.user_scope import Identity, UserScope
from reminders import api, schedule, store as store_mod

NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)  # 11:00 Cairo


@pytest.fixture
def scope(tmp_path):
    return UserScope(Identity("whatsapp", "201227269960", "guest"), base=tmp_path)


def _spec(**over):
    spec = {"text": "اشرب مية", "zone": "Africa/Cairo",
            "repeat": {"kind": "daily", "time": "07:00"},
            "route": {"platform": "whatsapp", "chat_id": "201227269960"}}
    spec.update(over)
    return spec


def test_a_decided_schedule_is_stored_exactly_as_written(scope):
    record = api.create_schedule(_spec(), scope=scope, now=NOW)

    assert record["repeat"] == {"kind": "daily", "time": "07:00", "zone": "Africa/Cairo"}
    assert record["local_due"] == "2026-12-21T07:00:00+02:00"
    assert record["route"]["chat_id"] == "201227269960"
    saved = store_mod.ReminderStore.for_scope(scope).load()
    assert [item["id"] for item in saved["reminders"]] == [record["id"]]


def test_a_one_moment_schedule_is_stored_exactly_as_written(scope):
    record = api.create_schedule(_spec(repeat=None, when="2026-12-21T07:00:00"), scope=scope, now=NOW)

    assert record["repeat"] is None
    assert record["local_due"] == "2026-12-21T07:00:00+02:00"


@pytest.mark.parametrize("spec, missing", [
    ({"text": "x", "repeat": {"kind": "daily", "time": "07:00"}}, ("zone",)),
    ({"zone": "Africa/Cairo", "repeat": {"kind": "daily", "time": "07:00"}}, ("text",)),
    ({"text": "x", "zone": "Africa/Cairo"}, ("when", "repeat")),
    ({"text": "x", "zone": "Africa/Cairo", "repeat": {"kind": "weekly"}}, ("time", "days")),
])
def test_an_incomplete_schedule_is_refused_and_named(scope, spec, missing):
    with pytest.raises(schedule.SpecRefused) as refusal:
        api.create_schedule(spec, scope=scope, now=NOW)

    assert set(missing) <= set(refusal.value.missing)


def test_a_field_this_cannot_honour_is_refused_not_ignored(scope):
    with pytest.raises(schedule.SpecRefused) as refusal:
        api.create_schedule(_spec(priority="high"), scope=scope, now=NOW)

    assert "priority" in refusal.value.missing


def test_a_schedule_is_never_read_in_a_zone_nobody_stated(scope):
    with pytest.raises(schedule.SpecRefused):
        api.create_schedule({"text": "x", "when": "2026-12-21T07:00:00"}, scope=scope, now=NOW)


def test_the_speakers_own_space_is_where_it_lands(scope, tmp_path):
    api.create_schedule(_spec(), scope=scope, now=NOW)

    assert (tmp_path / scope.identity.key / "utility" / store_mod.FILE_NAME).is_file()
