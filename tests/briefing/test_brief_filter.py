"""What earns a place: the rules first, one narrow band for judgement, and a quiet morning that says so."""

from datetime import UTC, date, datetime

from briefing.filter import JUDGE_BAND, score, select
from briefing.model import Item, SourceFeed
from briefing.sources import SourceSpec, register

TODAY = date(2026, 12, 20)
NOW = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)


def _spec(name="probe", *, floor=0.5, cap=None, judge=False, order=1):
    return register(
        SourceSpec(
            name=name,
            label={"ar": name, "en": name},
            fetch=lambda: SourceFeed(items=()),
            render_line=lambda item, ctx: f"• {item.title}",
            groups={"main": {"ar": "main", "en": "main"}},
            floor=floor,
            group_cap=cap or {},
            judge=judge,
            order=order,
        )
    )


def _feed(name, *items):
    return {name: SourceFeed(items=tuple(items))}


def _item(key, *, weight=0.9, group="main", source="probe", title=None):
    return Item(source=source, key=key, title=title or key, group=group, weight=weight)


def test_what_clears_the_floor_is_sent():
    _spec()
    selection = select(_feed("probe", _item("a")), {}, today=TODAY, history={})
    assert [item.key for item in selection.items] == ["a"]
    assert selection.quiet is False


def test_a_morning_with_nothing_worth_sending_says_so_instead_of_padding():
    _spec()
    selection = select(_feed("probe", _item("a", weight=0.1)), {}, today=TODAY, history={})
    assert selection.quiet is True
    assert selection.considered == 1
    assert selection.dropped == 1


def test_a_thing_that_ends_today_outranks_the_same_thing_that_does_not():
    item = _item("a", weight=0.4)
    urgent = Item(source="probe", key="b", title="b", group="main", weight=0.4, ends_date="2026-12-20")
    assert score(urgent, {}, TODAY, {}) > score(item, {}, TODAY, {})


def test_something_already_sent_is_worth_less_each_time():
    item = _item("a")
    fresh = score(item, {}, TODAY, {})
    twice = score(item, {}, TODAY, {"a": {"sent": 2, "passed": 0}})
    assert twice < fresh


def test_what_he_passed_over_before_is_worth_less_still():
    item = _item("a")
    assert score(item, {}, TODAY, {"a": {"sent": 1, "passed": 2}}) < score(item, {}, TODAY, {"a": {"sent": 1, "passed": 0}})


def test_a_group_cap_keeps_the_best_and_counts_the_rest():
    _spec(cap={"main": 2})
    items = [_item("a"), _item("b", weight=0.8), _item("c", weight=0.7)]
    selection = select(_feed("probe", *items), {}, today=TODAY, history={})
    assert [item.key for item in selection.items] == ["a", "b"]
    assert selection.sections[0].dropped == {"main": 1}


def test_judgement_is_asked_only_about_the_band_under_the_floor():
    _spec(judge=True)
    asked = {}

    def judge(items, criteria=""):
        asked["items"] = [item.key for item in items]
        return {items[0].key}, True

    borderline = _item("border", weight=0.5 * (1 + JUDGE_BAND) / 2 + 0.02)
    clear = _item("clear", weight=0.95)
    hopeless = _item("hopeless", weight=0.05)
    selection = select(_feed("probe", borderline, clear, hopeless), {}, today=TODAY, history={}, judge_fn=judge)
    assert asked["items"] == ["border"]
    assert {item.key for item in selection.items} == {"clear", "border"}
    assert selection.judged is True


def test_a_judgement_that_cannot_run_keeps_only_what_the_rules_settled():
    _spec(judge=True)

    def broken(items, criteria=""):
        raise RuntimeError("no model")

    borderline = _item("border", weight=0.5 * (1 + JUDGE_BAND) / 2 + 0.02)
    selection = select(_feed("probe", borderline, _item("clear", weight=0.95)), {}, today=TODAY,
                       history={}, judge_fn=broken)
    assert {item.key for item in selection.items} == {"clear"}
    assert selection.judged is False


def test_a_source_that_declares_no_judgement_never_reaches_a_model():
    _spec(judge=False)
    called = []
    borderline = _item("border", weight=0.4)
    select(_feed("probe", borderline), {}, today=TODAY, history={},
           judge_fn=lambda items, criteria="": called.append(items) or (set(), True))
    assert called == []


def test_what_he_asked_for_more_of_is_raised_above_the_floor():
    _spec()
    item = _item("a", weight=0.4, title="Vampire Party")
    weights = {"term:vampire": 1.0}
    assert select(_feed("probe", item), {}, today=TODAY, history={}).quiet is True
    selection = select(_feed("probe", item), weights, today=TODAY, history={})
    assert selection.quiet is False
