"""The few lines that ride the turn: the rule this change is owned by, and what decides it.

A note is not a summary of a document and not an invitation to read one. It carries the owning
skill, the brief the framework already sliced for that skill, and the check that will judge the
change - so the turn reads the rule instead of deriving architecture from scratch, and the check's
verdict outranks any review of the code.

It rides the current user message as a sidecar and never the system prompt: the prompt prefix is
cached per conversation and mutating it would re-key every call of the conversation.
"""

from __future__ import annotations

import re

from architecture.route import Owner

# A new project starts from the framework's scaffolder, not from a skill: it lays down the docs,
# the hooks and the gate and leak configs, so the project is checked against the same rules the
# existing ones are from its first commit.
_NEW_PROJECT = re.compile(
    r"\b(?:new|from scratch|greenfield)\b.{0,24}\b(?:project|service|app|application|repo)\b"
    r"|\b(?:project|service|app|application)\b.{0,16}\bfrom scratch\b"
    r"|مشروع جديد|تطبيق جديد|من الصفر|سيرفس جديد",
    re.IGNORECASE,
)

# A note is read on the turn it rides, so it stays a note: the brief is already budgeted by the
# framework, and a brief that arrives longer than this is cut at a paragraph rather than pasted.
MAX_NOTE_CHARS = 9000


def build(owner: Owner, task: str = "") -> str:
    """The note for one routed change."""
    lines = [
        "ARCHITECTURE - read before any code is written.",
        f"Owning skill{' (closest of two)' if owner.ambiguous else ''}: {owner.skill}"
        + (f" ({owner.category})" if owner.category else "")
        + (f". Also routed: {', '.join(owner.also)}." if owner.also else "."),
    ]
    if task and _NEW_PROJECT.search(task):
        lines.append(
            "This is a new project: start it with `python scripts/wa create <name> --yes --dir <path>` "
            "so it carries the docs, the hooks and the gate configuration from its first commit."
        )
    if owner.checks:
        lines.append("The check decides, not a review of the code:")
        lines.extend(f"  {check.command}" for check in owner.checks)
        lines.append(
            "A failing check stops the change; fix the finding, then re-run it."
        )
    else:
        lines.append(
            "No deterministic check ships with this skill: follow its decisions, and say in the "
            "commit message which decision the change turns on."
        )
    if owner.plan:
        lines.append(
            f"Multi-step change: bind it to a checked plan before the first edit - "
            f'`python scripts/wa plan init {owner.plan} --objective "<what done means>"`, then '
            f"`python scripts/wa plan brief {owner.plan}`. The plan is a file, so a compaction does "
            f"not cost the reasoning again, and `python scripts/wa plan check {owner.plan}` runs "
            f"before the push."
        )
    if owner.brief:
        lines.append(
            f"Brief (~{owner.brief_tokens} of ~{owner.full_tokens} tokens, "
            "the sections that change a decision):"
        )
        lines.append(owner.brief)
        lines.append(
            "Reference chapters are read on demand only, when the brief names one: "
            "vendor/well-architected/references/. Never load the set."
        )
    note = "\n".join(lines)
    if len(note) > MAX_NOTE_CHARS:
        note = (
            note[:MAX_NOTE_CHARS].rstrip()
            + "\n[note cut: read the full skill with `python scripts/wa skills brief "
            + owner.skill
            + " --budget 3000`]"
        )
    return note
