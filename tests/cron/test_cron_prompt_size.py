"""A cron job's request has a ceiling, whatever its script or its notepad prints.

Field failure: four scheduled jobs started failing with "the job's request grew too large for the
model". The prompt a cron run sends is assembled from state that grows on its own - a pre-run
script's stdout, an upstream job's output, a durable notepad - and none of it was bounded.
"""

import pytest

from cron import scheduler_prompt


def _job(**extra):
    job = {"id": "j1", "name": "backup", "prompt": "summarise the backup"}
    job.update(extra)
    return job


@pytest.fixture
def huge_script(monkeypatch):
    """A pre-run script that prints ~600 KB, as a backup or a scrape does."""
    body = "collected line of output\n" * 24_000
    monkeypatch.setattr(
        scheduler_prompt._script, "_run_job_script", lambda *a, **k: (True, body)
    )
    return body


def test_a_huge_script_output_is_clipped_before_it_reaches_the_model(huge_script):
    prompt = scheduler_prompt._build_job_prompt(_job(script="backup.sh"))
    assert len(prompt) <= scheduler_prompt._MAX_ASSEMBLED_PROMPT_CHARS
    assert "omitted" in prompt or "clipped" in prompt.lower()
    # The instruction the job exists for survives the clip.
    assert "summarise the backup" in prompt


def test_a_small_script_output_is_untouched(monkeypatch):
    body = "collected line of output\n" * 10
    monkeypatch.setattr(
        scheduler_prompt._script, "_run_job_script", lambda *a, **k: (True, body)
    )
    prompt = scheduler_prompt._build_job_prompt(_job(script="backup.sh"))
    assert body.strip() in prompt
    assert "omitted" not in prompt


def test_the_whole_prompt_is_capped_however_many_parts_it_has(monkeypatch, huge_script):
    """Notepad + context + script output together must still fit the ceiling."""
    monkeypatch.setattr(
        scheduler_prompt, "_inject_context_from", lambda job, prompt: (prompt, False)
    )
    from cron import notepad

    monkeypatch.setattr(
        notepad, "render_notepad_section", lambda job_id: "## Job notepad\n- cursor: " + ("x" * 60_000) + "\n\n"
    )
    prompt = scheduler_prompt._build_job_prompt(_job(script="backup.sh"))
    assert len(prompt) <= scheduler_prompt._MAX_ASSEMBLED_PROMPT_CHARS
    assert "summarise the backup" in prompt


def test_a_large_per_run_context_is_clipped_too(monkeypatch):
    prompt = scheduler_prompt._build_job_prompt(
        _job(), extra_prompt="context line\n" * 24_000
    )
    assert len(prompt) <= scheduler_prompt._MAX_ASSEMBLED_PROMPT_CHARS
    assert "summarise the backup" in prompt
