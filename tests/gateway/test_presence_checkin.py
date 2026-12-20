"""The check-in follows his learned rhythm, not a timer."""

import random
from datetime import datetime, timedelta

from gateway.presence_checkin import (PresenceState, PresenceStore, due, in_quiet_hours,
                                      is_his_night, is_usually_present, observe, tone_for)


def _learned(hours=(9, 10, 11), days=7, start=datetime(2026, 12, 10, 9, 0)):
    state = PresenceState(enabled=True)
    for day in range(days):
        for hour in hours:
            observe(state, start + timedelta(days=day, hours=hour - 9, minutes=5))
    return state


def test_it_learns_the_hours_he_talks_in():
    state = _learned()
    assert is_usually_present(state, 10)
    assert not is_usually_present(state, 3)


def test_it_notices_him_missing_at_his_usual_hour():
    state = _learned()
    assert due(state, datetime(2026, 12, 17, 10, 30)) is not None


def test_silence_at_an_hour_he_is_normally_quiet_says_nothing():
    state = _learned()
    assert due(state, datetime(2026, 12, 17, 3, 0)) is None
    assert due(state, datetime(2026, 12, 17, 23, 30)) is None
    assert is_his_night(state, 3)


def test_it_stays_quiet_inside_the_normal_silence():
    state = _learned()
    state.last_message_at = datetime(2026, 12, 17, 10, 0).isoformat()
    assert due(state, datetime(2026, 12, 17, 10, 20)) is None


def test_the_pattern_updates_as_he_changes():
    state = _learned()
    assert not is_usually_present(state, 20)
    for day in range(7):
        observe(state, datetime(2026, 12, 18, 20, 5) + timedelta(days=day))
    assert is_usually_present(state, 20)


def test_the_wait_varies_between_cycles():
    from gateway.presence_checkin import _jitter
    values = {round(_jitter(0, rng=random.Random(seed)), 3) for seed in range(6)}
    assert len(values) > 1


def test_tone_warms_with_the_gap():
    assert tone_for(1.0, 0) != tone_for(12.0, 0)


def test_one_unanswered_checkin_is_the_allowance():
    state = _learned()
    state.unanswered = True
    assert due(state, datetime(2026, 12, 17, 12, 0)) is None


def test_his_reply_resets_and_teaches(tmp_path):
    store = PresenceStore(tmp_path)
    store.set_enabled(True)
    store.note_message(datetime(2026, 12, 20, 9, 5))
    state = store.load()
    state.unanswered = True
    store.save(state)
    store.note_message(datetime(2026, 12, 20, 9, 45))
    after = store.load()
    assert after.unanswered is False and after.last_checkin_at is None
    assert after.hours["9"]["count"] == 2


def test_quiet_hours_hold_it_even_without_a_pattern():
    assert in_quiet_hours(datetime(2026, 12, 20, 23, 30))
    assert due(PresenceState(enabled=True), datetime(2026, 12, 20, 23, 30)) is None


def test_it_is_off_until_he_turns_it_on(tmp_path):
    state = PresenceStore(tmp_path).load()
    assert state.enabled is False
    assert due(state, datetime(2026, 12, 20, 12, 0)) is None
