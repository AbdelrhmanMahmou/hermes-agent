"""The tool reads the transcripts and reports the repeats; it writes nothing."""

import json

import pytest

from tools import skill_candidates_tool as mod
from tools.skill_candidates_tool import skill_candidates_tool, steps_from_rows


class Row:
    def __init__(self, role, content="", tool_calls=(), tool_name=""):
        self.role = role
        self.content = content
        self.tool_calls = tool_calls
        self.tool_name = tool_name


def _call(name):
    return {"function": {"name": name}}


def test_a_user_turn_keeps_the_tools_it_called():
    rows = [
        Row("user", "check the site"),
        Row("assistant", "", tool_calls=[_call("browser"), _call("read_page")]),
        Row("tool", "", tool_name="write_file"),
        Row("assistant", "done"),
    ]
    steps = steps_from_rows(rows)
    assert len(steps) == 1
    assert steps[0].request == "check the site"
    assert steps[0].tools == ("browser", "read_page")


def test_two_turns_are_two_steps():
    rows = [
        Row("user", "first"),
        Row("assistant", "", tool_calls=[_call("terminal")]),
        Row("user", "second"),
        Row("assistant", "", tool_calls=[_call("write_file")]),
    ]
    steps = steps_from_rows(rows)
    assert [step.request for step in steps] == ["first", "second"]
    assert steps[1].tools == ("write_file",)


def test_a_store_without_tool_calls_falls_back_to_the_results():
    rows = [
        Row("user", "pull the numbers"),
        Row("tool", "", tool_name="terminal"),
        Row("tool", "", tool_name="write_file"),
    ]
    steps = steps_from_rows(rows)
    assert len(steps) == 1
    assert steps[0].tools == ("terminal", "write_file")
    assert steps[0].request == "pull the numbers"


def test_a_text_block_list_is_read_as_text():
    rows = [Row("user", [{"type": "text", "text": "check the site"}])]
    assert steps_from_rows(rows)[0].request == "check the site"


@pytest.fixture()
def repeated(monkeypatch):
    from tools.skill_candidates import Step

    browse = ("browser", "read_page", "write_file")
    steps = []
    for i in range(3):
        steps.append(Step(request=f"check site {i}", tools=browse))
        steps.append(Step(request=f"unrelated {i}", tools=(f"tool_{i}",)))
    monkeypatch.setattr(mod, "_read_steps", lambda ids, reader=None: (steps, 1))


def test_the_report_says_how_often_and_what_asked(repeated):
    payload = json.loads(skill_candidates_tool(session_id="s1"))
    assert payload["success"] is True
    assert payload["count"] == 1
    top = payload["candidates"][0]
    assert top["count"] == 3
    assert "ran 3 times" in top["why"]
    assert "check site" in top["why"]
    assert top["name"]
    assert "skill_manage" in top["next"]


def test_the_limit_bounds_the_list(monkeypatch):
    from tools.skill_candidates import Step

    steps = []
    for tool in ("alpha", "beta", "gamma"):
        steps.extend(Step(request=f"{tool} run", tools=(tool,)) for _ in range(3))
    monkeypatch.setattr(mod, "_read_steps", lambda ids, reader=None: (steps, 1))
    payload = json.loads(skill_candidates_tool(limit=2, session_id="s1"))
    assert payload["count"] == 3
    assert len(payload["candidates"]) == 2


def test_nothing_repeated_reports_nothing(monkeypatch):
    from tools.skill_candidates import Step

    monkeypatch.setattr(mod, "_read_steps", lambda ids, reader=None: ([Step("one off", ("terminal",))], 1))
    payload = json.loads(skill_candidates_tool(session_id="s1"))
    assert payload["count"] == 0
    assert payload["candidates"] == []


def test_a_broken_store_is_an_error_not_a_traceback(monkeypatch):
    def boom(ids, reader=None):
        raise RuntimeError("store locked")

    monkeypatch.setattr(mod, "_read_steps", boom)
    payload = json.loads(skill_candidates_tool(session_id="s1"))
    assert "success" in payload
    assert "store locked" in json.dumps(payload)


class FakeTranscript:
    """A store whose read_transcript records the request it was given."""

    def __init__(self, rows):
        self.rows = rows
        self.requests = []

    def read_transcript(self, session_id, request=None):
        self.requests.append((session_id, request))
        if request is not None and getattr(request, "limit", None):
            return tuple(self.rows[-request.limit:])
        return tuple(self.rows)


class FakePersistence:
    def __init__(self, rows):
        self.messages = FakeTranscript(rows)

    def ready(self):
        return True


def _browsing_rows(turns):
    rows = []
    for i in range(turns):
        rows.append(Row("user", f"check site {i}"))
        rows.append(Row("assistant", "", tool_calls=[_call("browser"), _call("read_page")]))
    return rows


def test_a_session_is_read_bounded_not_end_to_end():
    """A 400K-message session must not be materialised to keep its last 400 rows."""
    store = FakePersistence(_browsing_rows(5))
    mod._read_steps(["s1"], reader=store)
    (session_id, request), = store.messages.requests
    assert session_id == "s1"
    assert request is not None, "the read must carry a bounded request"
    assert request.latest is True
    assert request.limit == mod.MAX_MESSAGES_PER_SESSION


def test_the_bounded_read_still_yields_the_repeats():
    store = FakePersistence(_browsing_rows(6))
    steps, read = mod._read_steps(["s1"], reader=store)
    assert read == 1
    assert len(steps) == 6
    assert steps[0].tools == ("browser", "read_page")
