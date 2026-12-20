"""The repairs a rule already prescribes, applied without a model call.

A repair is a table entry, not a plan: it knows the shape the repository's rule names and the
rewrite that shape takes. When the code does not have that shape the repair changes nothing and
says why - the loop then escalates instead of guessing at a rewrite no rule asked for.

The table is keyed by rule id, so a rule with no entry has no repair and the loop refuses it. That
is the whole policy: the loop only writes code the repository has already described.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from architecture.findings import Finding


@dataclass(frozen=True)
class Applied:
    """What a repair did: the files it rewrote, or the reason it rewrote nothing."""

    changed: bool
    paths: tuple[str, ...] = ()
    summary: str = ""
    detail: str = ""


class Repair(Protocol):
    """One rule's rewrite. ``feedback`` is the previous attempt's check output, when there was one."""

    rule: str

    def apply(
        self, finding: Finding, root: Path, feedback: str | None = None
    ) -> Applied: ...


# A logged message that also took the exception as its argument: the placeholder is what the rule
# calls a message-only log, so it goes when the traceback arrives.
_PLACEHOLDERS = (": %s", " %s", ":%s", "%s")

_LOGGERS = frozenset({"logger", "log"})


class TracebackLogging:
    """BLE001: a catch-all boundary logs the traceback instead of the message alone.

    The rule's remedy is ``logger.exception(...)`` or ``exc_info=True``. The rewrite keeps the
    call and the message and moves the caught exception from the format arguments to
    ``exc_info=True``, which is the shape the repository's own accepted handlers use.
    """

    rule = "BLE001"

    def apply(
        self, finding: Finding, root: Path, feedback: str | None = None
    ) -> Applied:
        path = root / finding.path
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, SyntaxError) as exc:
            return Applied(
                False, detail=f"the file could not be read and parsed: {exc}"
            )
        handler = _handler_at(tree, finding.line)
        if handler is None:
            return Applied(
                False,
                detail=f"no `except` handler starts at {finding.path}:{finding.line}",
            )
        call = _log_call(handler, handler.name or "")
        if call is None:
            return Applied(
                False,
                detail="the handler does not log the exception it caught, so this rule's"
                " rewrite has no call to move",
            )
        replacement = _rewritten(source, call)
        if replacement is None:
            return Applied(
                False,
                detail="the logging call is not the shape this rule's rewrite knows"
                " (one message, the caught exception as its only argument)",
            )
        start, end = _span(source, call)
        updated = source[:start] + replacement + source[end:]
        if updated == source:
            return Applied(False, detail="the handler already logs the traceback")
        updated = _without_name(updated, handler.lineno, handler.name or "")
        path.write_text(updated, encoding="utf-8")
        return Applied(
            True,
            (finding.path,),
            "log the traceback where the handler swallows it",
        )


def _handler_at(tree: ast.AST, line: int) -> ast.ExceptHandler | None:
    """The handler that starts on ``line``, or None: the finding names its own line."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and node.lineno == line:
            return node
    return None


def _log_call(handler: ast.ExceptHandler, caught: str) -> ast.Call | None:
    """The logger call that took the caught exception as its last argument."""
    if not caught:
        return None
    for node in ast.walk(handler):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
            continue
        if func.value.id not in _LOGGERS:
            continue
        last = node.args[-1]
        if isinstance(last, ast.Name) and last.id == caught:
            return node
    return None


def _rewritten(source: str, call: ast.Call) -> str | None:
    """The call with the exception moved into ``exc_info=True``, or None for a shape it does not know."""
    if call.keywords or len(call.args) != 2:
        return None
    first = call.args[0]
    if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
        return None
    message = _without_placeholder(first.value)
    func = ast.get_source_segment(source, call.func)
    if message is None or not func:
        return None
    return f"{func}({json.dumps(message, ensure_ascii=False)}, exc_info=True)"


def _without_placeholder(text: str) -> str | None:
    """The message with the exception's placeholder and the punctuation that introduced it gone."""
    for marker in _PLACEHOLDERS:
        if marker in text:
            head = text.split(marker, 1)[0]
            return head.rstrip(": ").rstrip() or text.replace(marker, "", 1).strip()
    return None


def _without_name(source: str, line: int, caught: str) -> str:
    """Drop ``as <caught>`` once the traceback carries it: a name nothing reads is its own finding."""
    if not caught:
        return source
    handler = _handler_at(ast.parse(source), line)
    if handler is None:
        return source
    if any(
        isinstance(node, ast.Name) and node.id == caught for node in ast.walk(handler)
    ):
        return source
    lines = source.splitlines(keepends=True)
    header = lines[handler.lineno - 1]
    lines[handler.lineno - 1] = header.replace(f" as {caught}", "", 1)
    return "".join(lines)


def _span(source: str, call: ast.Call) -> tuple[int, int]:
    """Character offsets of the call. ast columns count UTF-8 bytes, so they are converted."""
    lines = source.splitlines(keepends=True)
    start = sum(len(line) for line in lines[: call.lineno - 1]) + _char_index(
        lines[call.lineno - 1], call.col_offset
    )
    end = sum(len(line) for line in lines[: call.end_lineno - 1]) + _char_index(
        lines[call.end_lineno - 1], call.end_col_offset
    )
    return start, end


def _char_index(line: str, byte_column: int) -> int:
    return len(line.encode("utf-8")[:byte_column].decode("utf-8", "ignore"))


REPAIRS: dict[str, Repair] = {repair.rule: repair for repair in (TracebackLogging(),)}


def repair_for(rule: str) -> Repair | None:
    """The repair registered for a rule, or None: an unregistered rule is a refusal, not a guess."""
    return REPAIRS.get(rule)


__all__ = ["REPAIRS", "Applied", "Repair", "TracebackLogging", "repair_for"]
