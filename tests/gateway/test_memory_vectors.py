"""Local vectors: find a note by meaning-ish overlap, with no network and no model."""

from __future__ import annotations

import json
import math

import pytest

from gateway import memory_consolidate as mc
from gateway import memory_files as mf
from gateway import memory_vectors as mv


@pytest.fixture()
def root(tmp_path):
    return tmp_path / "memory"


def _unit(vector):
    return math.sqrt(sum(v * v for v in vector))


def test_an_embedding_is_deterministic_and_unit_length():
    first = mv.embed("تقارير المشروع بالعربي")
    assert first == mv.embed("تقارير المشروع بالعربي")
    assert _unit(first) == pytest.approx(1.0, abs=1e-6)


def test_an_empty_text_embeds_to_zero_without_dividing_by_zero():
    vector = mv.embed("   ")
    assert _unit(vector) == 0.0
    assert mv.cosine(vector, mv.embed("anything")) == 0.0


def test_arabic_inflections_land_close():
    # "التقارير" / "تقرير": the article and the plural ending must not hide the same word.
    # 0.23 is the honest ceiling of shards without a model - what matters is that it is far
    # above an unrelated pair, which is what makes the ranking below work.
    same = mv.cosine(mv.embed("التقارير"), mv.embed("تقرير"))
    unrelated = mv.cosine(mv.embed("التقارير"), mv.embed("الكشري والفلافل"))
    assert same > 0.2
    assert same > 2.5 * unrelated


def test_english_inflections_land_close():
    assert mv.cosine(mv.embed("deploy the server"), mv.embed("deploying servers")) > 0.2


def test_unrelated_texts_stay_far_apart():
    assert mv.cosine(mv.embed("lunch with sara on friday"), mv.embed("quarterly tax filing")) < 0.2


def test_the_best_note_wins_the_search(root):
    mf.write_note(root, "preference", "reports", title="التقارير", body="عايز التقارير تبقى بالعربي")
    mf.write_note(root, "preference", "food", title="الأكل", body="بيحب الكشري والفلافل")
    mf.write_note(root, "preference", "travel", title="السفر", body="بيسافر دايماً بالقطار")
    hits = mv.search(root, "تقرير بالعربي")
    assert hits and hits[0].id == "reports"


def test_search_ignores_an_expired_note_unless_asked(root):
    mf.write_note(root, "preference", "p1", title="لغة", body="التقارير بالعربي دايماً")
    mf.supersede(root, "preference", "p1", body="التقارير بالإنجليزي دايماً", now=1_800_000_000)
    now = 1_800_000_001
    assert "p1" not in [note.id for note in mv.search(root, "التقارير بالعربي", now=now)]
    assert "p1" in [note.id for note in mv.search(root, "التقارير بالعربي", now=now, include_expired=True)]


def test_the_index_covers_only_current_notes(root):
    mf.write_note(root, "preference", "p1", title="a", body="first value")
    mf.supersede(root, "preference", "p1", body="second value", now=1_800_000_000)
    index = mv.build_index(root, now=1_800_000_001)
    assert "p1" not in index["vectors"]
    assert any(note_id.startswith("p1-") for note_id in index["vectors"])
    assert json.loads((root / mv.INDEX_FILE).read_text(encoding="utf-8"))["count"] == index["count"]


def test_search_works_without_an_index(root):
    mf.write_note(root, "person", "sara", title="سارة", body="بتشتغل في التصميم")
    assert mv.search(root, "التصميم")[0].id == "sara"


def test_a_corrupt_index_is_ignored_not_fatal(root):
    mf.write_note(root, "person", "sara", title="سارة", body="بتشتغل في التصميم")
    (root / mv.INDEX_FILE).write_text("{not json", encoding="utf-8")
    assert mv.search(root, "التصميم")[0].id == "sara"


def test_the_nightly_pass_builds_the_index(root):
    mf.write_note(root, "person", "sara", title="سارة", body="بتشتغل في التصميم")
    report = mc.run(root, now=1_800_000_000)
    assert (root / mv.INDEX_FILE).exists()
    assert report["indexed"] == 1
