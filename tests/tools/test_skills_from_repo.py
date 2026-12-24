"""Repo to skills: which directories are procedures, and the SKILL.md each one becomes."""

import textwrap
from pathlib import Path

from tools.skills_from_repo import describe, extract, find_units, render_skill


def _repo(root):
    """A small fixture: one runnable procedure, one nested one, one loose directory, one heavy one."""
    deploy = root / "release-tool"
    deploy.mkdir()
    (deploy / "README.md").write_text(
        textwrap.dedent(
            """\
            # Release the service

            Tag, build, push, then verify the running version.

            ## Steps
            1. Run `./release.sh patch`.
            2. Check `curl -s localhost/version`.
            """
        )
    )
    (deploy / "release.sh").write_text("#!/bin/sh\necho release\n")
    nested = root / "tools" / "backup"
    nested.mkdir(parents=True)
    (nested / "README.md").write_text(
        "# Nightly backup\n\nCopy the data dir, then rotate.\n"
    )
    (nested / "backup.py").write_text("print('backup')\n")
    loose = root / "notes"
    loose.mkdir()
    (loose / "README.md").write_text("# Notes\n\nJust words.\n")
    heavy = root / "node_modules" / "left-pad"
    heavy.mkdir(parents=True)
    (heavy / "README.md").write_text("# left-pad\n")
    (heavy / "index.js").write_text("module.exports = 1\n")


def test_only_directories_that_run_and_explain_themselves_are_candidates(tmp_path):
    _repo(tmp_path)
    names = [unit.name for unit in find_units(tmp_path)]
    assert names == ["release-tool", "backup"], names


def test_each_candidate_becomes_a_skill_with_the_loader_s_frontmatter(tmp_path):
    _repo(tmp_path)
    written = extract(tmp_path, tmp_path / "out")
    assert [path.parent.name for path in written] == ["release-tool", "backup"]
    text = (tmp_path / "out" / "release-tool" / "SKILL.md").read_text()
    assert text.startswith(
        "---\nname: release-tool\ndescription: Release the service.\n"
    )
    assert "## Procedure" in text and "./release.sh patch" in text
    assert "`release.sh`" in text
    assert "# Release the service" in text


def test_the_description_fits_the_authoring_limit():
    long_title = "A very long procedure title that keeps going well past the sixty character limit"
    described = describe(long_title)
    assert described.endswith(".") and len(described) <= 60, described


def test_a_repository_with_nothing_reusable_yields_nothing(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "README.md").write_text("# Notes\n")
    assert extract(tmp_path, tmp_path / "out") == []
    assert not (tmp_path / "out").exists()


def test_an_empty_readme_still_produces_a_skill(tmp_path):
    unit = tmp_path / "thing"
    unit.mkdir()
    (unit / "README.md").write_text("# Thing\n")
    (unit / "Makefile").write_text("all:\n\techo hi\n")
    (only,) = find_units(tmp_path)
    text = render_skill(only)
    assert "README is the procedure" in text


def test_a_huge_readme_does_not_become_a_huge_skill(tmp_path):
    """A README can be any size; the skill it produces is read by a prompt, so it is bounded."""
    from tools.skills_from_repo import MAX_BODY_CHARS, find_units, render_skill

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "Makefile").write_text("all:\n\t@true\n", encoding="utf-8")
    (repo / "README.md").write_text("# Big\n" + ("step line\n" * 200_000), encoding="utf-8")
    skill = render_skill(find_units(repo)[0])
    assert len(skill) < MAX_BODY_CHARS + 2_000
    assert "Truncated" in skill


def test_the_walk_stops_at_the_depth_it_judges(tmp_path, monkeypatch):
    """A repository can be huge below the depth the extractor reads: node_modules alone is thousands
    of directories. The walk must prune, not enumerate everything and filter afterwards."""
    import os as _os

    from tools import skills_from_repo

    repo = tmp_path / "repo"
    (repo / "node_modules" / "a" / "b" / "c" / "d").mkdir(parents=True)
    (repo / "node_modules" / "a" / "b" / "c" / "d" / "README.md").write_text("# deep\n", encoding="utf-8")
    (repo / "node_modules" / "a" / "b" / "c" / "d" / "Makefile").write_text("all:\n", encoding="utf-8")
    (repo / "pkg").mkdir()
    (repo / "pkg" / "README.md").write_text("# Pkg\n", encoding="utf-8")
    (repo / "pkg" / "Makefile").write_text("all:\n", encoding="utf-8")

    visited = []
    real_scandir = _os.scandir

    def recording_scandir(path="."):
        visited.append(str(path))
        return real_scandir(path)

    monkeypatch.setattr(skills_from_repo.os, "scandir", recording_scandir)
    units = skills_from_repo.find_units(repo)
    assert [unit.name for unit in units] == ["pkg"]
    deepest = max(len(Path(v).relative_to(repo).parts) for v in visited if Path(v) != repo)
    assert deepest <= 2, visited
    assert not any("node_modules" in Path(v).parts for v in visited), visited
