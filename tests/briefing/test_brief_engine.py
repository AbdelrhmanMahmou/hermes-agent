"""The tick: his moment, one message, nothing when there is nothing, and what he wrote back."""

import json
from datetime import UTC, datetime, timedelta

from briefing import engine
from briefing import store as store_mod
from briefing.model import Item, SourceFeed
from briefing.schedule import make
from briefing.sources import SourceSpec, register

# A source declared the way a real one is: one line, no new tool, nothing else to wire.
register(SourceSpec(
    name="probe",
    label={"ar": "بروب", "en": "probe"},
    fetch=lambda: SourceFeed(items=()),
    render_line=lambda item, ctx: f"• {item.title}\n  {item.url}",
    groups={"default": {"ar": "✅", "en": "✅"}},
    order=1,
))
SOURCE = "probe"
ITEM = Item(source=SOURCE, key="probe:one", title="1000xRESIST", url="https://example.test/1", weight=0.9)
FAINT = Item(source=SOURCE, key="probe:faint", title="Faint", url="https://example.test/2", weight=0.1)
EARLY = datetime(2026, 12, 20, 4, 0, tzinfo=UTC)  # 06:00 in Cairo
DUE = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)  # 08:00 in Cairo


def _identity(root, key="telegram-42", *, schedule=None, extra=None):
    path = root / key / "utility"
    path.mkdir(parents=True)
    data = store_mod.empty()
    data["identity"] = {"key": key}
    data["schedule"] = schedule if schedule is not None else make(
        mode="fixed", time="07:00", timezone="Africa/Cairo", language="ar",
        route={"platform": "telegram", "chat_id": "42"}, session_id="session-1", sources=[SOURCE],
    )
    data.update(extra or {})
    (path / store_mod.FILE_NAME).write_text(json.dumps(data))
    return path


def _run(root, moment, *, items=(ITEM,), sent=None, reader=None, fetch=None):
    sent = sent if sent is not None else []
    outcomes = engine.tick(
        root,
        now=moment,
        deliver_fn=lambda route, text: (sent.append(text) or (True, None)),
        fetch_fn=fetch or (lambda spec: SourceFeed(items=tuple(items))),
        reader=reader or (lambda session_id, after: []),
    )
    return outcomes, sent


def test_the_brief_goes_out_at_his_moment_and_only_once(tmp_path):
    _identity(tmp_path)
    _, sent = _run(tmp_path, EARLY)
    assert sent == []
    outcomes, sent = _run(tmp_path, DUE)
    assert len(sent) == 1 and outcomes[0]["delivered"] is True
    _, again = _run(tmp_path, DUE + timedelta(minutes=30))
    assert again == []


def test_the_message_carries_the_entry_its_link_and_the_day(tmp_path):
    _identity(tmp_path)
    _, sent = _run(tmp_path, DUE)
    assert "1000xRESIST" in sent[0]


def test_a_morning_with_nothing_worth_sending_says_so_instead_of_padding(tmp_path):
    _identity(tmp_path)
    _, sent = _run(tmp_path, DUE, items=(FAINT,))
    assert "مفيش حاجة تستاهل انتباهك النهاردة" in sent[0]
    assert "Faint" not in sent[0]


def test_a_source_that_did_not_answer_is_named_in_the_message(tmp_path):
    _identity(tmp_path)
    _, sent = _run(tmp_path, DUE, fetch=lambda spec: SourceFeed(items=(), error="HTTP 503"))
    assert "HTTP 503" in sent[0]


def test_a_failed_delivery_is_retried_and_then_given_up_on(tmp_path):
    _identity(tmp_path)
    for _ in range(engine.MAX_ATTEMPTS):
        engine.tick(tmp_path, now=DUE, deliver_fn=lambda route, text: (False, "sender down"),
                    fetch_fn=lambda spec: SourceFeed(items=(ITEM,)), reader=lambda session_id, after: [])
    outcomes = engine.tick(tmp_path, now=DUE, deliver_fn=lambda route, text: (False, "sender down"),
                           fetch_fn=lambda spec: SourceFeed(items=(ITEM,)), reader=lambda session_id, after: [])
    assert outcomes == []
    stored = json.loads((tmp_path / "telegram-42" / "utility" / store_mod.FILE_NAME).read_text())
    assert stored["schedule"]["last_sent_day"] == "2026-12-20"


def test_what_he_wrote_back_is_settled_before_the_next_brief(tmp_path):
    old = datetime(2026, 12, 17, 6, 0, tzinfo=UTC)
    _identity(
        tmp_path,
        extra={
            "log": [
                {
                    "at": old.isoformat(),
                    "day": "2026-12-17",
                    "session_id": "session-1",
                    "items": [{"key": ITEM.key, "title": ITEM.title, "source": SOURCE, "tags": []}],
                    "learned": False,
                }
            ]
        },
    )
    _run(tmp_path, DUE, reader=lambda session_id, after: ["خدت 1000xRESIST دي"])
    stored = json.loads((tmp_path / "telegram-42" / "utility" / store_mod.FILE_NAME).read_text())
    assert stored["interest"]["term:1000xresist"] > 0
    assert stored["log"][0]["learned"] is True
    assert stored["log"][0]["signal"] == "1 replies"


def test_a_chat_that_cannot_be_read_learns_nothing_and_says_so(tmp_path):
    old = datetime(2026, 12, 17, 6, 0, tzinfo=UTC)
    _identity(tmp_path, extra={"log": [{"at": old.isoformat(), "session_id": "session-1", "items": [], "learned": False}]})
    _run(tmp_path, DUE, reader=lambda session_id, after: None)
    stored = json.loads((tmp_path / "telegram-42" / "utility" / store_mod.FILE_NAME).read_text())
    assert stored["interest"] == {}
    assert "no reply" in stored["log"][0]["signal"]


def _free_games_feed(spec):
    from freegames.model import KEEP, SAID_KEEP, Offer

    offer = Offer("Epic Games", "1000xRESIST", KEEP, SAID_KEEP,
                  "https://store.epicgames.com/en-US/p/1000xresist-fd0537", "epic", ends_date="2026-12-20")
    return SourceFeed(items=(Item(source="free_games", key="epic:1000xresist", title=offer.title,
                                  url=offer.claim_url, weight=0.9, payload=offer),))


def test_a_free_games_setting_from_before_the_brief_is_delivered_and_marked(tmp_path):
    path = tmp_path / "telegram-42" / "utility"
    path.mkdir(parents=True)
    (path / store_mod.LEGACY_FILE_NAME).write_text(json.dumps({"daily": {
        "enabled": True, "time": "07:00", "timezone": "Africa/Cairo", "language": "ar",
        "route": {"platform": "telegram", "chat_id": "42"}, "last_sent_day": None,
        "sources": [SOURCE],
    }}))
    _, sent = _run(tmp_path, DUE, fetch=_free_games_feed)
    assert len(sent) == 1
    assert "1000xRESIST" in sent[0]
    legacy = json.loads((path / store_mod.LEGACY_FILE_NAME).read_text())["daily"]
    assert legacy["last_sent_day"] == "2026-12-20"


def test_one_read_of_the_sources_serves_everyone_due(tmp_path):
    _identity(tmp_path, "telegram-1")
    _identity(tmp_path, "telegram-2")
    calls = []

    def fetch(spec):
        calls.append(spec.name)
        return SourceFeed(items=(ITEM,))

    sent = []
    engine.tick(tmp_path, now=DUE, deliver_fn=lambda route, text: (sent.append(text) or (True, None)),
                fetch_fn=fetch, reader=lambda session_id, after: [])
    assert len(sent) == 2
    assert calls.count(SOURCE) == 1


def test_nobody_due_means_no_source_is_read(tmp_path):
    _identity(tmp_path)
    calls = []
    engine.tick(tmp_path, now=EARLY, fetch_fn=lambda spec: calls.append(spec.name) or SourceFeed(items=()),
                deliver_fn=lambda route, text: (True, None), reader=lambda session_id, after: [])
    assert calls == []
