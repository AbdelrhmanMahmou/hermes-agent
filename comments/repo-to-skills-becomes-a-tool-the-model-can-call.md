# Repo to skills becomes a tool the model can call

- commit: (this commit)
- date: 2026-12-21

`tools/skills_from_repo.py` landed as a library nothing called. This is the surface that triggers it:
`skills_from_repo` takes the repository's path and reports what it found (each candidate is a
directory with a README and something that runs), and only writes when called again with
`apply=true`. The write goes to this profile's own `skills/from-repo-<owner>/`, which is where the
gateway already looks, so the next turn can load what the repository taught instead of rediscovering
it. Still deterministic: no model call, same repository in, same skills out.

The prompt surface is regenerated in the same commit (`tests/ci/test_prompt_surface.py` 5/5 green).
Merging still needs the `hermes-agent-core` approval for the snapshot, which this run cannot obtain.

`tests/tools/test_skills_from_repo_tool.py` (3 tests): it reports candidates and writes nothing until
asked, `apply` writes one `SKILL.md` per candidate under the profile with the README's own steps, and
a missing path or a repository with nothing reusable is answered rather than crashed on.
