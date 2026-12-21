"""``skills_from_repo``: turn a repository the person sent into skills they can load next turn.

The extraction itself is ``tools/skills_from_repo.py`` - deterministic, no model call. This is the
surface that triggers it and puts the result where the gateway already looks for a profile's skills,
so the next turn can load what the repository taught instead of rediscovering it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from gateway.user_scope import scope_from_env
from hermes_constants import get_hermes_home
from tools.registry import registry, tool_error
from tools.skills_from_repo import extract, find_units


def _skills_root() -> Path:
    """Where an extracted skill goes: this profile's own skills directory."""
    return get_hermes_home() / "skills"


def _owner() -> str:
    scope = scope_from_env()
    raw = str(scope.identity.key or scope.identity.user_id or "unknown")
    return (
        "".join(char if char.isalnum() else "-" for char in raw).strip("-") or "unknown"
    )


def skills_from_repo_tool(repo: str = "", apply: bool = False) -> str:
    """Read a repository, report what could become a skill, and write them when asked."""
    if not str(repo or "").strip():
        return tool_error("give the repository's path")
    root = Path(str(repo)).expanduser()
    if not root.is_dir():
        return tool_error(f"not a directory: {root}")
    units = find_units(root)
    candidates = [
        {"name": unit.name, "path": str(unit.path), "runs": list(unit.runnable)}
        for unit in units
    ]
    if not units:
        return json.dumps(
            {
                "success": True,
                "written": [],
                "candidates": [],
                "note": "no directory here carries both a README and something that runs",
            },
            ensure_ascii=False,
        )
    if not apply:
        return json.dumps(
            {
                "success": True,
                "written": [],
                "candidates": candidates,
                "note": "nothing written yet; call again with apply=true to store these as skills",
            },
            ensure_ascii=False,
        )
    target = _skills_root() / f"from-repo-{_owner()}"
    written = extract(root, target)
    return json.dumps(
        {
            "success": True,
            "written": [str(path) for path in written],
            "candidates": candidates,
            "root": str(target),
        },
        ensure_ascii=False,
    )


SKILLS_FROM_REPO_SCHEMA: dict[str, Any] = {
    "name": "skills_from_repo",
    "description": """Turn a repository the person sent into skills: what it repeats, written in the
format the gateway loads, so the next turn can use it instead of rediscovering it.

Call it with the repository's path and apply=false first to see what it found - each candidate is a
directory that carries a README and something that runs, i.e. a procedure rather than a pile of
files. Call it again with apply=true to write them: one `<slug>/SKILL.md` per candidate under this
profile's skills, with the README's own steps as the body. No model call is involved, so the same
repository always produces the same skills.""",
    "parameters": {
        "type": "object",
        "properties": {
            "repo": {
                "type": "string",
                "description": "Path to the repository or directory to read.",
            },
            "apply": {
                "type": "boolean",
                "description": "Write the skills; false only reports what it found.",
            },
        },
        "required": ["repo"],
    },
}

registry.register(
    name="skills_from_repo",
    toolset="skills_from_repo",
    schema=SKILLS_FROM_REPO_SCHEMA,
    handler=lambda args, **kw: skills_from_repo_tool(**args),
    description="Turn a repository into skills the next turn can load.",
    emoji="📦",
)
