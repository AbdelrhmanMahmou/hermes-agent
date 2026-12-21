"""Repo to skills: which directories are procedures, and the SKILL.md each one becomes."""

import textwrap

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
