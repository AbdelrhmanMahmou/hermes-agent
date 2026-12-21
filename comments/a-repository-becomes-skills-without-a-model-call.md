# A repository becomes skills without a model call

- commit: (this commit)
- date: 2026-12-21

He named this himself: a user sends a repo, the bot extracts the skills from it and stores them.
`tools/skills_from_repo.py` is the deterministic half - no model call, no network, no guessing.

A *directory* is a candidate when it carries a README and something that runs (a manifest, a
script, a compose file): the shape of a procedure rather than a pile of loose files. The repository
itself and its subdirectories to depth two are searched; `node_modules`, `.git`, `vendor`, `dist`,
`build` and virtualenvs are skipped. Each candidate becomes `<out>/<slug>/SKILL.md` with the
frontmatter the loader reads - name, a description held to the authoring standard's 60 characters
and ending in a period, version, author, license - and a body built from the README's own words, so
the steps are the repository's, not a paraphrase. The body names what runs in backticks, which is
the surface the skill standards ask for.

**Not wired yet, and said so in the module:** the tool the model calls to trigger this, and the
store a given person's extracted skills land in. `tools/skills_tool` already owns install and
validation, so pointing it at this output - and a snapshot regeneration, since that is a new tool
surface - is the next step.

`tests/tools/test_skills_from_repo.py` (5 tests) runs on a small fixture repository: a runnable
procedure, a nested one, a directory with only a README, and one under `node_modules`. It pins which
directories are chosen and in what order, the exact frontmatter, that the README's steps survive,
the 60-character description, that a repo with nothing reusable writes nothing at all, and that an
empty README still produces a valid skill.
