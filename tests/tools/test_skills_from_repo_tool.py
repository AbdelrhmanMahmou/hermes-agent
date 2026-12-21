"""The tool: it reports before it writes, and it writes under this profile's skills."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import skills_from_repo_tool as tool


@pytest.fixture
def repo(tmp_path):
    procedure = tmp_path / "repo" / "release-tool"
    procedure.mkdir(parents=True)
    (procedure / "README.md").write_text("# Release the service\n\nTag, build, push.\n")
    (procedure / "release.sh").write_text("#!/bin/sh\necho release\n")
    return tmp_path / "repo"


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "get_hermes_home", lambda: tmp_path / "hermes")
    identity = SimpleNamespace(
        platform="telegram", user_id="42", role="user", key="telegram:42"
    )
    monkeypatch.setattr(
        tool, "scope_from_env", lambda: SimpleNamespace(identity=identity)
    )
    return tmp_path / "hermes"


def test_it_reports_candidates_and_writes_nothing_until_asked(repo, home):
    reported = json.loads(tool.skills_from_repo_tool(str(repo)))
    assert [c["name"] for c in reported["candidates"]] == ["release-tool"]
    assert reported["written"] == []
    assert not (home / "skills").exists()


def test_apply_writes_one_skill_per_candidate_under_the_profile(repo, home):
    written = json.loads(tool.skills_from_repo_tool(str(repo), apply=True))
    assert written["written"] == [
        str(home / "skills" / "from-repo-telegram-42" / "release-tool" / "SKILL.md")
    ]
    text = Path(written["written"][0]).read_text()
    assert text.startswith(
        "---\nname: release-tool\ndescription: Release the service.\n"
    )
    assert "Tag, build, push." in text


def test_a_missing_path_and_an_empty_repository_are_answered(tmp_path, home):
    assert "not a directory" in tool.skills_from_repo_tool(str(tmp_path / "nope"))
    assert "give the repository's path" in tool.skills_from_repo_tool("")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert json.loads(tool.skills_from_repo_tool(str(empty)))["written"] == []
