"""Durable context is retrieved by meaning and cached, not stuffed into every prompt."""

from pathlib import Path

from gateway.platforms import reply_context


def test_project_record_lists_the_documentation_folder(tmp_path):
    (tmp_path / "comments").mkdir()
    (tmp_path / "comments" / "one-delivery-per-reply.md").write_text("# رد واحد\n\nنص", encoding="utf-8")
    lines = reply_context.project_record(tmp_path)
    assert lines and "one-delivery-per-reply.md" in lines[0]


def test_project_record_is_cached_between_calls(tmp_path, monkeypatch):
    (tmp_path / "comments").mkdir()
    (tmp_path / "comments" / "a.md").write_text("x", encoding="utf-8")
    reply_context.clear_cache()
    first = reply_context.project_record(tmp_path)
    reads = []
    real = Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: reads.append(self) or real(self, *a, **k))
    assert reply_context.project_record(tmp_path) == first
    assert reads == []  # unchanged folder: served from cache, no re-read


def test_missing_memory_root_is_not_an_error(tmp_path):
    assert reply_context.recall_memory("ورقة الشغل", root=tmp_path) == []


def test_assemble_puts_the_folder_in_front_of_the_recent_turns(tmp_path):
    (tmp_path / "comments").mkdir()
    (tmp_path / "comments" / "voice.md").write_text("# صوت", encoding="utf-8")
    text = reply_context.assemble(
        query="ابعتلي ورقة الشغل", project=tmp_path, memory=None,
        turns=[{"role": "user", "form": "text", "text": "ابعتلي ورقة الشغل"}])
    assert text.index("comments/") < text.index("Recent turns")


def test_assemble_without_sources_still_gives_the_turns():
    text = reply_context.assemble(query="x", turns=[{"role": "user", "form": "voice", "text": "أهلاً"}])
    assert "أهلاً" in text
