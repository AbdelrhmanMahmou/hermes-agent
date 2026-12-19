"""Structured memory files: one file per thing, an id that is the file name, live links.

The properties that matter: a note round-trips, the id cannot escape the directory, a
link resolves without a database, a dangling link is reported rather than hidden, and
the index says who points at whom.
"""

from __future__ import annotations

import pytest

from gateway import memory_files as mf


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "memory"


def test_a_note_round_trips_with_its_header(root):
    mf.write_note(root, "person", "hazem-ali", title="Hazem Ali: engineer", body="بيشتغل على Code2z.")
    note = mf.read_note(root, "person", "hazem-ali")
    assert note is not None
    assert note.title == "Hazem Ali: engineer"  # the colon survives YAML
    assert "Code2z" in note.body
    assert (root / "entities" / "people" / "hazem-ali.md").exists()


def test_the_id_cannot_leave_its_directory(root):
    for bad in ("../etc/passwd", "Hazem Ali", "a/b", ""):
        with pytest.raises(ValueError):
            mf.write_note(root, "person", bad, title="x")


def test_an_unknown_kind_is_refused(root):
    with pytest.raises(ValueError):
        mf.write_note(root, "planet", "mars", title="Mars")


def test_links_are_read_from_the_body_and_resolve_by_id(root):
    mf.write_note(root, "company", "code2z", title="Code2z")
    mf.write_note(root, "person", "hazem-ali", title="Hazem", body="بيدير [[code2z]].")
    note = mf.read_note(root, "person", "hazem-ali")
    assert note.links == ["code2z"]
    assert mf.resolve(root, "code2z").title == "Code2z"
    assert mf.backlinks(root, "code2z") == ["hazem-ali"]


def test_a_dangling_link_is_reported(root):
    mf.write_note(root, "person", "hazem-ali", title="Hazem", body="شغال في [[nowhere]].")
    assert mf.dangling(root) == {"hazem-ali": ["nowhere"]}


def test_the_index_lists_notes_with_link_counts(root):
    mf.write_note(root, "company", "code2z", title="Code2z")
    mf.write_note(root, "person", "hazem-ali", title="Hazem", body="[[code2z]]")
    text = mf.index(root, "company")
    assert "[[code2z]]" in text and "بيرجع له: 1" in text
    path = mf.write_index(root, "company")
    assert path.exists() and "code2z" in path.read_text(encoding="utf-8")


def test_search_reads_titles_aliases_and_bodies(root):
    mf.write_note(root, "tool", "hermes", title="Hermes", aliases=["بوت"], body="gateway على الماكينة")
    assert [n.id for n in mf.search(root, "بوت")] == ["hermes"]
    assert [n.id for n in mf.search(root, "ماكينة")] == ["hermes"]
    assert mf.search(root, "  ") == []


def test_writing_again_replaces_the_body_and_bumps_the_time(root):
    mf.write_note(root, "workstream", "launch", title="Launch", body="first")
    first = mf.read_note(root, "workstream", "launch")
    mf.write_note(root, "workstream", "launch", title="Launch", body="second")
    second = mf.read_note(root, "workstream", "launch")
    assert "second" in second.body and "first" not in second.body
    assert second.updated_at >= first.updated_at


def test_every_kind_has_its_own_directory(root):
    for kind in mf.KINDS:
        mf.write_note(root, kind, "sample", title="Sample")
    for kind, folder in mf.KINDS.items():
        assert (root / folder / "sample.md").exists(), kind


# ── validity: a fact stops being true, it is not overwritten ────────────────


def test_a_new_note_is_current_with_an_open_end(root):
    mf.write_note(root, "preference", "report-language", title="لغة التقرير", body="بالعربي")
    note = mf.read_note(root, "preference", "report-language")
    assert note.valid_from > 0
    assert note.valid_to is None
    assert mf.is_current(note) is True


def test_supersede_closes_the_old_note_and_keeps_it(root):
    mf.write_note(root, "preference", "report-language", title="لغة التقرير", body="بالعربي")
    mf.supersede(root, "preference", "report-language", body="بالإنجليزي",
                 reason="غيّر رأيه", now=1_800_000_000)
    old = mf.read_note(root, "preference", "report-language")
    assert old.valid_to == 1_800_000_000
    assert "بالعربي" in old.body  # the old value is still readable
    assert mf.is_current(old, now=1_800_000_001) is False


def test_the_replacement_is_current_and_names_what_it_replaced(root):
    mf.write_note(root, "preference", "report-language", title="لغة التقرير", body="بالعربي")
    path = mf.supersede(root, "preference", "report-language", body="بالإنجليزي", now=1_800_000_000)
    new = mf.parse(path.read_text(encoding="utf-8"), path=str(path))
    assert new.supersedes == "report-language"
    assert "بالإنجليزي" in new.body
    assert mf.is_current(new, now=1_800_000_001) is True


def test_current_notes_excludes_the_superseded_one(root):
    mf.write_note(root, "preference", "p1", title="p1", body="old")
    mf.supersede(root, "preference", "p1", body="new", now=1_800_000_000)
    current = mf.current_notes(root, "preference", now=1_800_000_001)
    assert len(current) == 1
    assert "new" in current[0].body


def test_search_does_not_answer_with_an_expired_fact(root):
    mf.write_note(root, "preference", "p1", title="لغة", body="بالعربي دايماً")
    mf.supersede(root, "preference", "p1", body="بالإنجليزي دايماً", now=1_800_000_000)
    now = 1_800_000_001
    assert [n.id for n in mf.search(root, "بالعربي", now=now)] == []
    assert [n.id for n in mf.search(root, "بالعربي", include_expired=True, now=now)]


def test_history_reads_the_chain_in_order(root):
    mf.write_note(root, "preference", "p1", title="p1", body="first")
    second = mf.supersede(root, "preference", "p1", body="second", now=1_800_000_000)
    second_id = mf.parse(second.read_text(encoding="utf-8")).id
    mf.supersede(root, "preference", second_id, body="third", now=1_800_000_100)
    chain = mf.history(root, "preference", "p1")
    assert next(n.id for n in chain) == "p1"
    assert len(chain) == 3
    assert "third" in chain[-1].body


def test_superseding_a_note_that_does_not_exist_is_an_error(root):
    with pytest.raises(KeyError):
        mf.supersede(root, "preference", "nope", body="x")


def test_a_broken_validity_date_does_not_crash_the_read(root):
    (root / "preferences").mkdir(parents=True)
    (root / "preferences" / "p1.md").write_text(
        "---\nid: p1\ntype: preference\ntitle: \"x\"\nvalid_from: not-a-number\n---\nbody\n",
        encoding="utf-8",
    )
    note = mf.read_note(root, "preference", "p1")
    assert note is not None and note.valid_from == 0.0


# ── the parse cache ─────────────────────────────────────────────────────────


def test_a_changed_file_is_read_again(root):
    mf.write_note(root, "preference", "p1", title="p1", body="النسخة الأولى")
    assert "الأولى" in mf.read_note(root, "preference", "p1").body
    mf.write_note(root, "preference", "p1", title="p1", body="النسخة التانية")
    assert "التانية" in mf.read_note(root, "preference", "p1").body


def test_a_caller_mutating_a_note_cannot_poison_the_cache(root):
    mf.write_note(root, "preference", "p1", title="p1", body="الأصل")
    first = mf.read_note(root, "preference", "p1")
    first.body = "اتغير في الذاكرة"
    first.aliases.append("x")
    second = mf.read_note(root, "preference", "p1")
    assert second.body.strip() == "الأصل"
    assert second.aliases == []


def test_search_sees_a_note_written_after_the_first_search(root):
    mf.write_note(root, "person", "sara", title="سارة", body="تصميم")
    mf.search(root, "تصميم")
    mf.write_note(root, "person", "omar", title="عمر", body="تصميم برضه")
    assert {note.id for note in mf.search(root, "تصميم")} == {"sara", "omar"}


def test_two_supersedes_in_the_same_second_do_not_overwrite_each_other(root):
    mf.write_note(root, "preference", "p1", title="p1", body="first")
    first = mf.supersede(root, "preference", "p1", body="second", now=1_800_000_000)
    first_id = mf.parse(first.read_text(encoding="utf-8")).id
    second = mf.supersede(root, "preference", first_id, body="third", now=1_800_000_000)
    second_id = mf.parse(second.read_text(encoding="utf-8")).id
    assert first_id != second_id
    assert "second" in mf.read_note(root, "preference", first_id).body
    chain = mf.history(root, "preference", "p1")
    assert [note.body.split()[0] for note in chain] == ["first", "second", "third"]


def test_the_index_reads_the_notes_once_not_once_per_note(root, monkeypatch):
    """Rendering the index used to walk every note again for each note: quadratic on a real store."""
    for i in range(6):
        mf.write_note(root, "person", f"p{i}", title=f"p{i}", body=f"[[p{(i + 1) % 6}]]")

    calls = []
    real = mf.notes

    def counting(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(mf, "notes", counting)
    text = mf.index(root)

    assert len(calls) <= 2, f"notes() اتنده {len(calls)} مرة على 6 ملاحظات"
    assert "بيرجع له: 1" in text


def test_the_index_counts_backlinks_from_the_whole_store(root):
    mf.write_note(root, "person", "sara", title="سارة", body="بتشتغل مع [[omar]]")
    mf.write_note(root, "person", "omar", title="عمر", body="زميل [[sara]]")
    text = mf.index(root)
    assert text.count("بيرجع له: 1") == 2
