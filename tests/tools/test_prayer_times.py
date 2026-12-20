"""Prayer times are computed locally and match the published Cairo table."""

from datetime import date, datetime

from tools.prayer_times_tool import PLACES, compute, next_prayer, prayer_times_tool

CAIRO = {"lat": 30.0444, "lon": 31.2357, "tz_name": "Africa/Cairo", "method": "egyptian"}


def test_cairo_winter_matches_the_published_table():
    # Aladhan API, method 5 (Egyptian General Authority of Survey), 20 Dec 2026.
    times = compute(date(2026, 12, 20), **CAIRO)["times"]
    assert times == {"fajr": "05:13", "sunrise": "06:46", "dhuhr": "11:53",
                     "asr": "14:40", "maghrib": "16:59", "isha": "18:22"}


def test_cairo_summer_matches_and_handles_daylight_time():
    times = compute(date(2026, 6, 15), **CAIRO)["times"]
    assert times == {"fajr": "04:08", "sunrise": "05:53", "dhuhr": "12:56",
                     "asr": "16:31", "maghrib": "19:58", "isha": "21:31"}


def test_the_place_and_method_are_configurable():
    riyadh = PLACES["riyadh"]
    times = compute(date(2026, 12, 20), lat=riyadh["lat"], lon=riyadh["lon"],
                    tz_name=riyadh["tz"], method=riyadh["method"])["times"]
    assert times["fajr"] and times["isha"]
    assert times != compute(date(2026, 12, 20), **CAIRO)["times"]


def test_the_tool_answers_json_without_a_network():
    answer = prayer_times_tool(place="cairo", when="2026-12-20")
    assert '"success": true' in answer and '"fajr": "05:13"' in answer


def test_unknown_place_without_coordinates_asks_for_them():
    assert '"success": false' in prayer_times_tool(place="nowhere")


def test_next_prayer_is_after_now():
    moment = datetime(2026, 12, 20, 12, 0, tzinfo=__import__("zoneinfo").ZoneInfo("Africa/Cairo"))
    nxt = next_prayer(moment, lat=CAIRO["lat"], lon=CAIRO["lon"], tz_name=CAIRO["tz_name"])
    assert nxt and nxt["prayer"] == "asr"
