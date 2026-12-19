"""The memory-file pass runs from the housekeeping thread, once a day, and never breaks it."""

from __future__ import annotations

from gateway import memory_consolidate
from gateway.run_housekeeping_memory import consolidate_memory_files


def test_the_chore_consolidates_the_profile_memory_dir(monkeypatch, tmp_path):
    import hermes_constants

    seen = []
    monkeypatch.setattr(hermes_constants, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(memory_consolidate, "run_if_due", lambda root, **k: seen.append(root))
    consolidate_memory_files()
    assert seen == [tmp_path / "memories"]


def test_a_pass_that_finds_nothing_to_do_says_nothing(monkeypatch, tmp_path, caplog):
    import hermes_constants

    quiet = {"notes": 3, "backfilled": [], "closed": [], "duplicates": [],
             "dangling": {}, "stale": [], "indexes": []}
    monkeypatch.setattr(hermes_constants, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(memory_consolidate, "run_if_due", lambda root, **k: quiet)
    with caplog.at_level("INFO"):
        consolidate_memory_files()
    assert not caplog.records


def test_a_repair_is_reported_once(monkeypatch, tmp_path, caplog):
    import hermes_constants

    report = {"notes": 3, "backfilled": ["a"], "closed": [], "duplicates": [],
              "dangling": {}, "stale": [], "indexes": []}
    monkeypatch.setattr(hermes_constants, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(memory_consolidate, "run_if_due", lambda root, **k: report)
    with caplog.at_level("INFO"):
        consolidate_memory_files()
    assert "Memory files consolidated" in caplog.text


def test_a_not_due_tick_is_silent(monkeypatch, tmp_path, caplog):
    import hermes_constants

    monkeypatch.setattr(hermes_constants, "get_hermes_home", lambda: tmp_path)
    monkeypatch.setattr(memory_consolidate, "run_if_due", lambda root, **k: None)
    with caplog.at_level("INFO"):
        consolidate_memory_files()
    assert not caplog.records
