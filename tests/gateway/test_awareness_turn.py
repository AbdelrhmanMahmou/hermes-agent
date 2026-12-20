"""The gateway's own entry to the awareness layer: it reads a person's message, and nothing else.

Two things have to hold where it plugs into a turn. A system or plugin turn is not somebody
talking, so it is not read at all; and a reading that fails for any reason leaves the turn exactly
as it would have been, because an unanswered message is a worse failure than an unread one.
"""

import asyncio

from gateway import awareness_turn


class _Event:
    internal = False

    def __init__(self, text, internal=False):
        self.text = text
        self.internal = internal


class _Source:
    platform = "whatsapp"
    user_id = "+201227269960"


def test_a_system_turn_is_not_read_as_something_he_said():
    assert asyncio.run(awareness_turn.read_turn(_Event("فكرني بيهم كل يوم", internal=True), _Source(), [])) is None


def test_a_failure_to_read_returns_nothing_instead_of_raising(monkeypatch):
    import awareness.engine as engine

    def explode(*_args, **_kwargs):
        raise RuntimeError("no store today")

    monkeypatch.setattr(engine, "before_turn", explode)

    assert asyncio.run(awareness_turn.read_turn(_Event("فكرني بيهم كل يوم"), _Source(), [])) is None
