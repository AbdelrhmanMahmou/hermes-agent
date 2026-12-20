"""The gateway's own entry to the framework: it reads a message for a change, and nothing else.

Three things have to hold where it plugs into a turn. A system or plugin turn is not somebody
asking for a change, so it is not routed at all. A message that is not a change to a codebase is
not routed either - the router must not spend a process spawn on "good morning". And a routing
failure of any kind leaves the turn exactly as it would have been, because an unanswered message is
a worse failure than an unrouted one.
"""

import asyncio

from gateway import architecture_turn


class _Event:
    internal = False

    def __init__(self, text, internal=False):
        self.text = text
        self.internal = internal


def test_a_system_turn_is_not_routed():
    assert asyncio.run(architecture_turn.route_turn(_Event("add a rate limit to the endpoint", internal=True))) is None


def test_a_message_that_is_not_a_change_is_not_routed():
    assert asyncio.run(architecture_turn.route_turn(_Event("good morning"))) is None


def test_a_routing_failure_leaves_the_turn_alone(monkeypatch):
    import architecture.turn

    def _boom(text):
        raise RuntimeError("the vendored CLI is gone")

    monkeypatch.setattr(architecture.turn, "note_for_message", _boom)
    assert asyncio.run(architecture_turn.route_turn(_Event("add a rate limit to the endpoint"))) is None
