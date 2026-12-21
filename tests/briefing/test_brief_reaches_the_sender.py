"""The brief's own route reaches the gateway's sender, once, with the brief's text.

Every other test in this folder hands `tick` a delivery double. This one leaves the real
`briefing.engine` -> `reminders.delivery.deliver` path in place and patches only the platform
sender at the bottom, so what is proven is the seam the brief actually uses in the gateway: the
route stored when the brief was set, turned into a target, carrying today's brief, once a day.
"""

import json
from datetime import UTC, datetime, timedelta

import gateway.outbound.send as outbound
from briefing import engine
from briefing import store as store_mod
from briefing.model import Item, SourceFeed
from briefing.schedule import make
from briefing.sources import SourceSpec, register

register(
    SourceSpec(
        name="probe",
        label={"ar": "بروب", "en": "probe"},
        fetch=lambda: SourceFeed(items=()),
        render_line=lambda item, ctx: f"• {item.title}\n  {item.url}",
        groups={"default": {"ar": "✅", "en": "✅"}},
        order=1,
    )
)
ITEM = Item(
    source="probe",
    key="probe:one",
    title="1000xRESIST",
    url="https://example.test/1",
    weight=0.9,
)
EARLY = datetime(2026, 12, 20, 4, 0, tzinfo=UTC)  # 06:00 in Cairo
DUE = datetime(2026, 12, 20, 6, 0, tzinfo=UTC)  # 08:00 in Cairo


def _identity(root, key="telegram-42"):
    path = root / key / "utility"
    path.mkdir(parents=True)
    data = store_mod.empty()
    data["identity"] = {"key": key}
    data["schedule"] = make(
        mode="fixed",
        time="07:00",
        timezone="Africa/Cairo",
        language="ar",
        route={"platform": "telegram", "chat_id": "42"},
        session_id="session-1",
        sources=["probe"],
    )
    (path / store_mod.FILE_NAME).write_text(json.dumps(data))
    return path


def _tick(root, moment):
    return engine.tick(
        root,
        now=moment,
        fetch_fn=lambda spec: SourceFeed(items=(ITEM,)),
        reader=lambda session_id, after: [],
    )


def test_the_stored_route_reaches_the_platform_sender_once_a_day(tmp_path, monkeypatch):
    sent = []

    def sender(payload):
        sent.append(payload)
        return json.dumps({"success": True})

    monkeypatch.setattr(outbound, "send_message_tool", sender)
    _identity(tmp_path)

    assert _tick(tmp_path, EARLY) == []
    assert sent == []

    outcomes = _tick(tmp_path, DUE)
    assert len(outcomes) == 1 and outcomes[0]["delivered"] is True, outcomes
    assert len(sent) == 1, sent
    assert sent[0]["target"] == "telegram:42"
    assert sent[0]["message"] == outcomes[0]["text"]
    assert "1000xRESIST" in sent[0]["message"]

    assert _tick(tmp_path, DUE + timedelta(minutes=30)) == []
    assert len(sent) == 1, sent
