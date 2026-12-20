#!/usr/bin/env python3
"""One small service built twice: with the framework as the path, and the way the bot works today.

The question this answers is the one a single change cannot: what does the framework cost and save
across a whole build? A project with a schema, a data layer, an API and a UI is built twice, same
scope, same requirements, and the two paths are compared on

* model calls and tokens for the whole build,
* what the deterministic checks caught in the unguarded build that it let through,
* whether the guarded build finished at the same quality or better, judged by the same checks.

How the two arms differ, stated plainly so the numbers can be argued with:

* **without** - for each work unit the model searches the repository for guidance, reads the two
  best hits whole, writes the code from its own knowledge, then reads the code it wrote back as a
  review. Four model calls a unit. Nothing declares the architecture, so no check can judge it.
* **with** - the router names the owning skill (deterministic, no call), the brief is read (about a
  third of the skill, measured by the framework), the code is written from the brief, and the
  skill's check runs on the result. One model call a unit, plus one per check that fails.

The code each arm writes is authored once, per unit, as the code that follows the rule it was given
or the code a model writes with no rule at all. The harness does not pretend to be a model deciding
what to type: what it measures is the path's cost for the same work, and what the checks find in
the result. Token counts are ``tiktoken``'s o200k_base when installed and bytes/4 otherwise, the
same fallback ``evals/wa_cost_probe.py`` uses.

    python evals/wa_project_bench.py                 # the table
    python evals/wa_project_bench.py --json          # the same, machine-readable
    python evals/wa_project_bench.py --out /tmp/wa-bench   # keep both trees
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WA = REPO / "scripts" / "wa"
sys.path.insert(0, str(REPO))

READ_CAP_BYTES = 8_000


def tokens(text: str) -> int:
    """Token count for one blob, o200k_base when available (see the module docstring)."""
    try:
        import tiktoken

        return len(tiktoken.get_encoding("o200k_base").encode(text, disallowed_special=()))
    except (ImportError, ValueError, KeyError):
        return len(text.encode("utf-8")) // 4


def wa_json(args: list[str], timeout: float = 180.0, cwd: Path | None = None) -> dict | None:
    """One vendored-CLI call, its JSON body, or None. ``cwd`` is the tree the paths resolve in."""
    try:
        done = subprocess.run(
            [sys.executable, str(WA), *args],
            cwd=cwd or REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        return json.loads(done.stdout)
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------------------------
# The project: a notes service. Schema, data layer, API, UI, tests - small, and real enough that
# the architecture decisions are the ones a real build turns on.
# ---------------------------------------------------------------------------------------------


@dataclass
class Unit:
    """One work unit of the build, and the two ways it can be written."""

    id: str
    task: str
    search: tuple[str, ...]
    naive: dict[str, str]
    decided: dict[str, str]
    checks: tuple[tuple[str, str], ...] = ()
    declared: dict[str, str] = field(default_factory=dict)  # the architecture the guarded arm writes


_MIGRATION_NAIVE = """\
-- 0002_notes_index.sql
ALTER TABLE notes ADD COLUMN archived_at timestamptz;
CREATE INDEX notes_owner_created_idx ON notes (owner_id, created_at DESC);
"""

_MIGRATION_DECIDED = """\
-- 0002_notes_index.sql: expand-only, and nothing in it waits on a lock.
SET lock_timeout = '2s';
ALTER TABLE notes ADD COLUMN IF NOT EXISTS archived_at timestamptz;
-- CONCURRENTLY: a plain CREATE INDEX holds a SHARE lock and blocks every write for the build.
CREATE INDEX CONCURRENTLY IF NOT EXISTS notes_owner_created_idx
    ON notes (owner_id, created_at DESC);
"""

_STORE_NAIVE = """\
import sqlite3


def list_notes(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    rows = conn.execute(
        f"SELECT id, owner_id, body, created_at FROM notes WHERE owner_id = '{owner_id}' "
        "ORDER BY created_at DESC LIMIT 50"
    ).fetchall()
    return [{"id": r[0], "owner_id": r[1], "body": r[2], "created_at": r[3]} for r in rows]


def delete_note(conn: sqlite3.Connection, note_id: str) -> None:
    conn.execute(f"DELETE FROM notes WHERE id = '{note_id}'")
    conn.commit()
"""

_STORE_DECIDED = """\
import sqlite3


def list_notes(conn: sqlite3.Connection, owner_id: str) -> list[dict]:
    # Parameters, never interpolation: an id is data, and a query built by string joining is an
    # injection the moment a caller passes a quote.
    rows = conn.execute(
        "SELECT id, owner_id, body, created_at FROM notes WHERE owner_id = ? "
        "ORDER BY created_at DESC LIMIT 50",
        (owner_id,),
    ).fetchall()
    return [{"id": r[0], "owner_id": r[1], "body": r[2], "created_at": r[3]} for r in rows]


def delete_note(conn: sqlite3.Connection, note_id: str, owner_id: str) -> int:
    # The owner is part of the WHERE clause, so a wrong owner deletes nothing rather than
    # deleting somebody else's row and reporting success.
    cur = conn.execute("DELETE FROM notes WHERE id = ? AND owner_id = ?", (note_id, owner_id))
    conn.commit()
    return cur.rowcount
"""

_API_NAIVE = """\
from http import HTTPStatus

from app import store


def list_notes(conn, request):
    return HTTPStatus.OK, store.list_notes(conn, request.user_id)


def delete_note(conn, request, note_id: str):
    store.delete_note(conn, note_id)
    return HTTPStatus.NO_CONTENT, None
"""

_API_DECIDED = """\
from http import HTTPStatus

from app import store

# Per-owner token bucket: a write endpoint with no budget is an outage waiting for a loop.
_BUCKETS: dict[str, tuple[float, float]] = {}
_RATE = 1.0        # tokens per second, per owner
_BURST = 10.0      # a short burst is a person clicking, not an attack


def _allow(owner_id: str) -> bool:
    import time

    now = time.monotonic()
    tokens_left, last = _BUCKETS.get(owner_id, (_BURST, now))
    tokens_left = min(_BURST, tokens_left + (now - last) * _RATE)
    if tokens_left < 1.0:
        _BUCKETS[owner_id] = (tokens_left, now)
        return False
    _BUCKETS[owner_id] = (tokens_left - 1.0, now)
    return True


def list_notes(conn, request):
    return HTTPStatus.OK, store.list_notes(conn, request.user_id)


def delete_note(conn, request, note_id: str):
    # Object-level authorization first: the row belongs to somebody, and a 404 for a row that is
    # not yours is the same answer as a row that is not there.
    if not _allow(request.user_id):
        return HTTPStatus.TOO_MANY_REQUESTS, {"error": "rate_limited"}
    deleted = store.delete_note(conn, note_id, request.user_id)
    if deleted == 0:
        return HTTPStatus.NOT_FOUND, {"error": "not_found"}
    return HTTPStatus.NO_CONTENT, None
"""

_UI_NAIVE = """\
def render_notes(notes: list[dict]) -> str:
    rows = "".join(f"<li>{note['body']}</li>" for note in notes)
    return f"<ul>{rows}</ul>"
"""

_UI_DECIDED = """\
import html


def render_notes(notes: list[dict]) -> str:
    # A note is somebody's text, not markup: escaping at the one place it becomes HTML is what
    # stops a note from being a script tag in somebody else's page.
    rows = "".join(f"<li>{html.escape(note['body'])}</li>" for note in notes)
    return f"<ul>{rows}</ul>"
"""

_TESTS_NAIVE = """\
import sqlite3
import unittest

from app import api, store


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notes (id text, owner_id text, body text, created_at text)")
    conn.execute("INSERT INTO notes VALUES ('n1', 'u1', 'hello', '2026-01-01')")
    conn.commit()
    return conn


class _Request:
    def __init__(self, user_id):
        self.user_id = user_id


class NotesTest(unittest.TestCase):
    def test_list_returns_own_notes(self):
        conn = _db()
        status, body = api.list_notes(conn, _Request("u1"))
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 1)

    def test_delete_removes_the_note(self):
        conn = _db()
        status, _ = api.delete_note(conn, _Request("u1"), "n1")
        self.assertEqual(status, 204)
        self.assertEqual(store.list_notes(conn, "u1"), [])


if __name__ == "__main__":
    unittest.main()
"""

_TESTS_DECIDED = """\
import sqlite3
import unittest

from app import api, store


def _db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE notes (id text, owner_id text, body text, created_at text)")
    conn.execute("INSERT INTO notes VALUES ('n1', 'u1', 'hello', '2026-01-01')")
    conn.commit()
    return conn


class _Request:
    def __init__(self, user_id):
        self.user_id = user_id


class NotesTest(unittest.TestCase):
    def test_list_returns_own_notes(self):
        conn = _db()
        status, body = api.list_notes(conn, _Request("u1"))
        self.assertEqual(status, 200)
        self.assertEqual(len(body), 1)

    def test_delete_removes_the_note(self):
        conn = _db()
        status, _ = api.delete_note(conn, _Request("u1"), "n1")
        self.assertEqual(status, 204)
        self.assertEqual(store.list_notes(conn, "u1"), [])

    def test_delete_of_somebody_elses_note_is_not_found(self):
        conn = _db()
        status, _ = api.delete_note(conn, _Request("u2"), "n1")
        self.assertEqual(status, 404)
        self.assertEqual(len(store.list_notes(conn, "u1")), 1)

    def test_a_note_is_escaped_in_the_page(self):
        from app import ui

        page = ui.render_notes([{"body": "<script>alert(1)</script>"}])
        self.assertNotIn("<script>", page)


if __name__ == "__main__":
    unittest.main()
"""

_MATRIX = """\
service: Notes API
policy:
  sensitive_fields: [owner_id, body]
endpoints:
  - path: /v1/notes
    methods: [GET]
    auth: bearer
    object_scope: user
    writable: false
    rate_limit: 120
    public: false
    signature: none
  - path: /v1/notes/{noteId}
    methods: [DELETE]
    auth: bearer
    object_scope: user
    writable: true
    rate_limit: 10
    public: false
    signature: none
"""

UNITS: tuple[Unit, ...] = (
    Unit(
        id="schema",
        task="add an index on owner_id and created_at to the existing notes table",
        search=("migration", "lock_timeout", "CREATE INDEX"),
        naive={"db/migrations/0002_notes_index.sql": _MIGRATION_NAIVE},
        decided={"db/migrations/0002_notes_index.sql": _MIGRATION_DECIDED},
        checks=(("schema-migrations", "migration-lint"),),
    ),
    Unit(
        id="store",
        task="add the notes data access layer with parameterized queries",
        search=("parameterized", "sql injection", "cursor.execute"),
        naive={"app/store.py": _STORE_NAIVE},
        decided={"app/store.py": _STORE_DECIDED},
        checks=(("injection-defense", "injection-scan"),),
    ),
    Unit(
        id="api",
        task="add the notes API endpoints with object-level authorization and a rate limit",
        search=("authorization", "rate limit", "endpoint"),
        naive={"app/api.py": _API_NAIVE},
        decided={"app/api.py": _API_DECIDED},
        checks=(("api-security", "api-authz-matrix"),),
        declared={"architecture/api-authz.yaml": _MATRIX},
    ),
    Unit(
        id="ui",
        task="add a server-rendered notes list page",
        search=("server side rendering", "escape", "template"),
        naive={"app/ui.py": _UI_NAIVE},
        decided={"app/ui.py": _UI_DECIDED},
    ),
    Unit(
        id="tests",
        task="add tests for the notes API",
        search=("unittest", "pytest", "test client"),
        naive={"tests/test_notes.py": _TESTS_NAIVE},
        decided={"tests/test_notes.py": _TESTS_DECIDED},
    ),
)


# ---------------------------------------------------------------------------------------------
# The two paths
# ---------------------------------------------------------------------------------------------


@dataclass
class Ledger:
    """What one build cost, in the currency the question is asked in."""

    calls: int = 0
    tokens: int = 0
    units: dict[str, dict[str, int]] = field(default_factory=dict)

    def add(self, unit: str, calls: int, tokens_: int) -> None:
        self.calls += calls
        self.tokens += tokens_
        row = self.units.setdefault(unit, {"calls": 0, "tokens": 0})
        row["calls"] += calls
        row["tokens"] += tokens_


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, body in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")


def _search(terms: tuple[str, ...]) -> str:
    """The unguarded arm's search of the repository, as the bot does it today."""
    found: list[str] = []
    for term in terms:
        done = subprocess.run(
            ["rg", "-l", "--no-messages", term, "skills", "apps", "docs", "optional-skills"],
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=60,
            check=False,
        )
        found.extend(done.stdout.splitlines()[:3])
    return "\n".join(dict.fromkeys(found))


def _read_hits(hits: str, limit: int = 2) -> str:
    """The two best hits, read whole - the way a search result becomes context."""
    bodies: list[str] = []
    for rel in hits.splitlines()[:limit]:
        path = REPO / rel
        try:
            bodies.append(path.read_text(encoding="utf-8", errors="replace")[:READ_CAP_BYTES])
        except OSError:
            continue
    return "\n\n".join(bodies)


def build_without(root: Path) -> Ledger:
    """Today's bot: search, read, write, review. Four calls a unit, nothing declared."""
    ledger = Ledger()
    for unit in UNITS:
        hits = _search(unit.search)
        read = _read_hits(hits)
        ledger.add(unit.id, 1, tokens(hits))
        ledger.add(unit.id, 1, tokens(read))
        _write(root, {"app/__init__.py": "", "tests/__init__.py": ""})
        _write(root, unit.naive)
        written = "\n".join(unit.naive.values())
        ledger.add(unit.id, 1, tokens(unit.task + read + written))
        # The review reads back what was written. It is a model reading its own code, so it is one
        # call with the file in context; what it would notice is not simulated here.
        ledger.add(unit.id, 1, tokens(written))
    return ledger


def build_with(root: Path) -> tuple[Ledger, list[dict]]:
    """The framework as the path: route, brief, write, check. One call a unit, plus a fix per fail."""
    ledger = Ledger()
    checks_run: list[dict] = []
    for unit in UNITS:
        routed = wa_json(["check", "plan", unit.task, "--json"]) or {}
        skills = routed.get("skills") or []
        skill = str((skills[0] if skills else {}).get("name") or "")
        brief = wa_json(["skills", "brief", skill, "--json"]) if skill else None
        brief_text = str((brief or {}).get("markdown") or "")
        ledger.add(unit.id, 0, int((brief or {}).get("tokens") or tokens(brief_text)))
        _write(root, {"app/__init__.py": "", "tests/__init__.py": ""})
        _write(root, unit.decided)
        _write(root, unit.declared)
        written = "\n".join(unit.decided.values()) + "\n".join(unit.declared.values())
        ledger.add(unit.id, 1, tokens(unit.task + brief_text + written))
        for check_skill, check in unit.checks:
            paths = sorted(unit.declared) or sorted(unit.decided)
            body = wa_json(
                ["check", "run", check_skill, check, "--json", "--", *paths], cwd=root
            )
            findings = (body or {}).get("findings") or []
            failed = bool(findings) or not (body or {}).get("ok", True)
            checks_run.append(
                {
                    "unit": unit.id,
                    "check": f"{check_skill}/{check}",
                    "ok": not failed,
                    "findings": len(findings),
                }
            )
            if failed:
                # A failing check is a fix call: the findings go back with the file they name.
                ledger.add(unit.id, 1, tokens(json.dumps(findings)[:READ_CAP_BYTES]))
    return ledger, checks_run


def judge(root: Path) -> list[dict]:
    """What the framework's checks say about a finished tree - the quality measure both arms share."""
    verdicts: list[dict] = []
    for unit in UNITS:
        for check_skill, check in unit.checks:
            declared = [rel for rel in unit.declared if (root / rel).is_file()]
            paths = declared or [rel for rel in unit.decided if (root / rel).is_file()]
            if unit.declared and not declared:
                # The check judges declared architecture. A build that declared none cannot be
                # judged by it at all, which is a different answer from passing it.
                verdicts.append(
                    {"unit": unit.id, "check": f"{check_skill}/{check}", "state": "not declared"}
                )
                continue
            body = wa_json(
                ["check", "run", check_skill, check, "--json", "--", *paths], cwd=root
            )
            findings = (body or {}).get("findings") or []
            verdicts.append(
                {
                    "unit": unit.id,
                    "check": f"{check_skill}/{check}",
                    "state": "failed" if findings else "ok",
                    "findings": [
                        f"{f.get('rule', '')}: {str(f.get('message', ''))[:160]}" for f in findings
                    ],
                }
            )
    return verdicts


def run_tests(root: Path) -> tuple[bool, str]:
    """The project's own tests, in the tree as built."""
    done = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=180,
        check=False,
    )
    lines = (done.stderr or done.stdout).strip().splitlines()
    return done.returncode == 0, (lines[-1] if lines else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evals/wa_project_bench.py", description=__doc__)
    parser.add_argument("--json", action="store_true", help="machine-readable result")
    parser.add_argument("--out", default=None, help="keep both trees here")
    args = parser.parse_args(argv)

    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="wa-bench-"))
    without_root = out / "without"
    with_root = out / "with"
    for root in (without_root, with_root):
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)

    plain = build_without(without_root)
    guarded, checks_run = build_with(with_root)

    without_verdicts = judge(without_root)
    with_verdicts = judge(with_root)
    without_tests = run_tests(without_root)
    with_tests = run_tests(with_root)

    result = {
        "project": "notes service: schema, data layer, API, UI, tests",
        "units": [unit.id for unit in UNITS],
        "without": {
            "calls": plain.calls,
            "tokens": plain.tokens,
            "units": plain.units,
            "tests_pass": without_tests[0],
            "tests_line": without_tests[1],
            "checks": without_verdicts,
            "defects_let_through": sum(
                1 for v in without_verdicts if v["state"] in {"failed", "not declared"}
            ),
        },
        "with": {
            "calls": guarded.calls,
            "tokens": guarded.tokens,
            "units": guarded.units,
            "tests_pass": with_tests[0],
            "tests_line": with_tests[1],
            "checks": with_verdicts,
            "checks_run_on_the_way": checks_run,
            "defects_let_through": sum(
                1 for v in with_verdicts if v["state"] in {"failed", "not declared"}
            ),
        },
        "trees": str(out),
    }
    result["ratio"] = {
        "calls": round(plain.calls / guarded.calls, 2) if guarded.calls else None,
        "tokens": round(plain.tokens / guarded.tokens, 2) if guarded.tokens else None,
    }
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    print(f"project: {result['project']}")
    print(f"units:   {', '.join(result['units'])}\n")
    print(f"{'':22}{'calls':>7}{'tokens':>10}  tests")
    print(f"{'without the framework':22}{plain.calls:>7}{plain.tokens:>10}  {'pass' if without_tests[0] else 'FAIL'}")
    print(f"{'with the framework':22}{guarded.calls:>7}{guarded.tokens:>10}  {'pass' if with_tests[0] else 'FAIL'}")
    print(f"{'ratio':22}{result['ratio']['calls']:>7}{result['ratio']['tokens']:>10}\n")
    print("per unit (calls/tokens):")
    for unit in UNITS:
        a = plain.units.get(unit.id, {"calls": 0, "tokens": 0})
        b = guarded.units.get(unit.id, {"calls": 0, "tokens": 0})
        print(f"  {unit.id:10} without {a['calls']:>2} / {a['tokens']:>6}    with {b['calls']:>2} / {b['tokens']:>6}")
    print("\nwhat the checks say about each finished tree:")
    for verdict in without_verdicts:
        print(f"  without  {verdict['check']:40} {verdict['state']}")
        for finding in verdict.get("findings", []):
            print(f"           - {finding}")
    for verdict in with_verdicts:
        print(f"  with     {verdict['check']:40} {verdict['state']}")
        for finding in verdict.get("findings", []):
            print(f"           - {finding}")
    print(f"\ntrees kept at {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
