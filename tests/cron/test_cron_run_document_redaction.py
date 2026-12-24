"""A cron run document is stored with its secrets scrubbed.

The stored document is what `hermes cron runs` prints, what the operator reads, and what a later job
injects as `context_from`. A credential the script printed must not survive the write.
"""


def test_a_run_document_is_stored_with_its_secrets_scrubbed(tmp_path, monkeypatch):
    """The stored run document is read by `hermes cron runs` and re-injected as context_from: a
    credential the script printed must not survive the write."""
    import cron.jobs as jobs_mod

    monkeypatch.setattr(jobs_mod, "_job_output_dir", lambda job_id: tmp_path / job_id)
    monkeypatch.setattr(jobs_mod, "ensure_dirs", lambda: None)
    monkeypatch.setattr(jobs_mod, "_ensure_cron_dir", lambda path: path.mkdir(parents=True, exist_ok=True))
    monkeypatch.setattr(jobs_mod, "_secure_dir", lambda path: None)
    monkeypatch.setattr(jobs_mod, "_secure_file", lambda path: None)
    monkeypatch.setattr(jobs_mod, "_prune_job_output", lambda *a, **k: 0)
    secret = "sk-ant-api03-" + "A1b2C3d4" * 6
    written = jobs_mod.save_job_output("job1", f"## Prompt\n\nbackup ok\nANTHROPIC_API_KEY={secret}\n")
    stored = written.read_text(encoding="utf-8")
    assert secret not in stored
    assert "backup ok" in stored
