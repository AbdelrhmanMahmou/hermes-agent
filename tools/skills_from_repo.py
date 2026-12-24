"""Turn a repository into skills: read what it repeats, write it in the format the gateway loads.

He sends a repo; the reusable part of it should become a skill the next turn can load, not a folder
the model has to rediscover. This is the deterministic half of that: no model call, no network. A
*directory* is a candidate when it carries a README and something that runs (a manifest, a script,
a compose file) - the shape of a procedure rather than a library of loose files. Each candidate
becomes `<out>/<slug>/SKILL.md` with the frontmatter the loader reads and a body built from the
README's own headings, so the steps are the repository's words and not a paraphrase.

Not wired yet: the tool the model calls to trigger this, and the store it lands in for a given
person (`tools/skills_tool` owns install/validation; pointing it at this output is the next step).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

MARKERS = ("README.md", "readme.md", "README.rst", "README.txt")
RUNNABLE = (
    "package.json",
    "pyproject.toml",
    "setup.py",
    "Makefile",
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yaml",
    "Dockerfile",
    "*.sh",
    "*.py",
    "*.mjs",
    "*.js",
)
SKIP = {
    "node_modules",
    ".git",
    "vendor",
    "dist",
    "build",
    ".venv",
    "venv",
    "__pycache__",
}
MAX_DESCRIPTION = 60
# A README can be any size - a generated changelog, a data file that happens to be named README.md,
# a vendored dump - and its text becomes a SKILL.md a prompt carries. Read a bounded head, and
# bound what the skill body keeps, so one repository cannot become a multi-megabyte skill.
MAX_README_CHARS = 64_000
MAX_BODY_CHARS = 16_000
_SLUG = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class Unit:
    """One directory that looks like a procedure: where it is, its README, and what runs."""

    path: Path
    readme: Path
    runnable: tuple[str, ...]

    @property
    def name(self) -> str:
        return slug(self.path.name)


def slug(text: str) -> str:
    return _SLUG.sub("-", text.strip().lower()).strip("-") or "skill"


def _runnable(directory: Path) -> tuple[str, ...]:
    found = []
    for marker in RUNNABLE:
        found.extend(sorted(p.name for p in directory.glob(marker) if p.is_file()))
    return tuple(dict.fromkeys(found))


def find_units(repo: Path, max_depth: int = 2) -> list[Unit]:
    """The candidate procedures under *repo*: the repo itself, and its subdirectories to *max_depth*.

    The walk prunes: it stops at *max_depth* and never enters a skipped directory, so a repository
    with a ``node_modules`` or a ``.venv`` costs one ``scandir`` instead of being enumerated in full
    and filtered afterwards.
    """
    units: list[Unit] = []
    root = Path(repo)
    for current, subdirs, _files in os.walk(root):
        directory = Path(current)
        depth = len(directory.relative_to(root).parts)
        subdirs[:] = sorted(name for name in subdirs if name not in SKIP and depth < max_depth)
        if any(part in SKIP for part in directory.relative_to(root).parts):
            continue
        readme = next(
            (directory / name for name in MARKERS if (directory / name).is_file()), None
        )
        runnable = _runnable(directory)
        if readme is not None and runnable:
            units.append(Unit(directory, readme, runnable))
    return sorted(units, key=lambda unit: str(unit.path))


def _title_and_body(readme: Path) -> tuple[str, list[str]]:
    with readme.open("r", encoding="utf-8", errors="replace") as handle:
        text = handle.read(MAX_README_CHARS)
    lines = [line.rstrip() for line in text.splitlines()]
    title = next(
        (line.lstrip("# ").strip() for line in lines if line.startswith("#")),
        readme.parent.name,
    )
    return title, lines


def describe(title: str) -> str:
    """One sentence, at most 60 chars, ending with a period - the authoring standard's limit."""
    sentence = " ".join(title.split()).rstrip(".")
    if len(sentence) > MAX_DESCRIPTION - 1:
        sentence = sentence[: MAX_DESCRIPTION - 1].rsplit(" ", 1)[0]
    return f"{sentence}."


def render_skill(unit: Unit) -> str:
    """The SKILL.md for one unit: frontmatter the loader reads, then the README's own headings."""
    title, lines = _title_and_body(unit.readme)
    steps = [line for line in lines if line.strip() and not line.startswith("# ")]
    body = "\n".join(steps).strip() or "_The repository's README is the procedure._"
    if len(body) > MAX_BODY_CHARS:
        body = (
            body[:MAX_BODY_CHARS].rstrip()
            + "\n\n_Truncated: the README is longer than a skill should carry; read the "
            "repository for the rest._"
        )
    runs = ", ".join(f"`{name}`" for name in unit.runnable)
    return (
        "---\n"
        f"name: {unit.name}\n"
        f"description: {describe(title)}\n"
        "version: 0.1.0\n"
        "author: extracted\n"
        "license: see the source repository\n"
        "---\n\n"
        f"# {title}\n\n"
        f"Extracted from `{unit.path.name}`. What runs there: {runs}.\n\n"
        f"## Procedure\n\n{body}\n"
    )


def extract(repo: Path, out: Path) -> list[Path]:
    """Write one SKILL.md per candidate unit under *out*; returns the files written."""
    written: list[Path] = []
    for unit in find_units(Path(repo)):
        target = Path(out) / unit.name / "SKILL.md"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(render_skill(unit), encoding="utf-8")
        written.append(target)
    return written
