"""The loop closes in one of three states, and the check decides which one.

These are behaviour contracts, not change detectors: what the loop does with a repair that fixes
the finding, a repair that does not, a repair that cannot act, a red gate, and a finding that does
not say enough to start. The rule is read before the change is applied, and no step is a model
call.
"""

import pytest

from architecture import loop
from architecture.findings import Finding
from architecture.repairs import Applied
from architecture.route import Check, Owner

OWNER = Owner(
    skill="error-handling-design",
    category="software-design",
    checks=(),
    brief="A catch-all boundary logs the traceback; a message-only log is still swallowed.",
)

FINDING = Finding(
    rule="BLE001",
    path="gateway/memory_inbox.py",
    line=103,
    scope="remember_authorized_turn",
    detail="blind `except Exception`",
    remedy="catch the exceptions this code can actually raise; a deliberate catch-all boundary"
    " must re-raise or log the traceback (`logger.exception(...)` or `exc_info=True`)",
    base="origin/main",
)


class FakeRepair:
    rule = "BLE001"

    def __init__(self, results=None):
        self.results = list(
            results or [Applied(True, (FINDING.path,), "log the traceback")]
        )
        self.calls = []

    def apply(self, finding, root, feedback=None):
        self.calls.append(feedback)
        return self.results[min(len(self.calls) - 1, len(self.results) - 1)]


@pytest.fixture(autouse=True)
def _routed(monkeypatch):
    monkeypatch.setattr(loop.route, "owner_for", lambda task: OWNER)
    monkeypatch.setattr(loop.route, "route", lambda task: None)
    monkeypatch.setattr(loop.route, "brief", lambda name, budget=1200: {"markdown": ""})
    monkeypatch.setattr(loop, "_commit", lambda *a, **k: "abc1234")


def _judge(*verdicts):
    seen = []

    def judge(finding, owner, root, before):
        seen.append(finding)
        return verdicts[min(len(seen) - 1, len(verdicts) - 1)]

    return judge


def test_a_finding_that_passes_its_check_reaches_the_gate_and_commits():
    outcome = loop.run(
        FINDING,
        repair=FakeRepair(),
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok (branch)"),
    )

    assert outcome.state == loop.GREEN
    assert len(outcome.steps) == 1
    assert outcome.commit == "abc1234"
    assert outcome.model_calls == 0
    assert "error-handling-design" in outcome.rule


def test_a_failing_check_is_retried_with_its_own_output():
    repair = FakeRepair()
    outcome = loop.run(
        FINDING,
        repair=repair,
        judge=_judge(
            (False, "lane: gateway/memory_inbox.py:103 BLE001"), (True, "lane: clean")
        ),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert outcome.state == loop.GREEN
    assert len(outcome.steps) == 2
    assert repair.calls[1] == "lane: gateway/memory_inbox.py:103 BLE001"


def test_attempts_are_bounded_and_end_in_a_one_word_escalation():
    outcome = loop.run(
        FINDING,
        repair=FakeRepair(),
        judge=_judge((False, "lane: still there")),
        gate_run=lambda root, base: (True, "ok"),
        attempts=3,
    )

    assert outcome.state == loop.ESCALATED
    assert len(outcome.steps) == 3
    assert outcome.question.endswith("yes or no")
    assert outcome.evidence == "lane: still there"
    assert outcome.commit == ""
    assert "lane: still there" in outcome.report()


def test_a_repair_that_changes_nothing_escalates_instead_of_looping():
    repair = FakeRepair([Applied(False, detail="the handler logs something else")])
    outcome = loop.run(
        FINDING,
        repair=repair,
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert outcome.state == loop.ESCALATED
    assert len(repair.calls) == 1
    assert "logs something else" in outcome.report()


def test_an_incomplete_finding_is_refused_before_anything_is_written():
    repair = FakeRepair()
    outcome = loop.run(
        Finding(rule="BLE001", path="", line=0, scope="", detail="", remedy="x"),
        repair=repair,
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert outcome.state == loop.REFUSED
    assert "no file" in outcome.reason
    assert repair.calls == []


def test_a_rule_with_no_repair_is_refused_not_guessed():
    outcome = loop.run(
        Finding(
            rule="FILE_LINES",
            path="gateway/run.py",
            line=1,
            scope="<module>",
            detail="lines 4891 > 4878",
            remedy="offset the growth in the same PR",
        ),
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert outcome.state == loop.REFUSED
    assert "no repair is registered for FILE_LINES" in outcome.reason


def test_no_route_means_no_rule_and_no_change(monkeypatch):
    monkeypatch.setattr(loop.route, "owner_for", lambda task: None)
    repair = FakeRepair()
    outcome = loop.run(
        FINDING,
        repair=repair,
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert outcome.state == loop.REFUSED
    assert "router named no skill" in outcome.reason
    assert repair.calls == []


def test_a_red_gate_never_commits(monkeypatch):
    committed = []
    monkeypatch.setattr(
        loop, "_commit", lambda *a, **k: committed.append(a) or "abc1234"
    )
    outcome = loop.run(
        FINDING,
        repair=FakeRepair(),
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (False, "failed\nsmoke: skill-authoring-standards"),
    )

    assert outcome.state == loop.ESCALATED
    assert committed == []
    assert "skill-authoring-standards" in outcome.evidence


def test_a_gate_that_did_not_run_is_not_green():
    outcome = loop.run(
        FINDING,
        repair=FakeRepair(),
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (
            False,
            "did not run: the framework CLI is not built",
        ),
    )

    assert outcome.state == loop.ESCALATED
    assert outcome.commit == ""


def test_the_rule_is_read_before_the_change_is_applied(monkeypatch):
    tasks = []
    monkeypatch.setattr(
        loop.route, "owner_for", lambda task: tasks.append(task) or OWNER
    )
    repair = FakeRepair()
    loop.run(
        FINDING,
        repair=repair,
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert tasks == [FINDING.task()]
    assert "BLE001" in tasks[0] and FINDING.path in tasks[0]


def test_the_loop_never_commits_on_a_protected_branch(tmp_path):
    with pytest.raises(loop.Guard):
        loop.guard("main")


def test_a_usage_line_is_filled_only_when_the_loop_can_fill_it():
    scan = Owner(
        skill="error-handling-design",
        category="software-design",
        checks=(
            Check(
                id="error-contract",
                summary="",
                command="python3 scripts/error_contract.py scan PATH... [--marker TEXT] [--json]",
            ),
        ),
    )
    argv = loop.check_argv(scan, "gateway/memory_inbox.py")

    assert argv is not None
    assert "gateway/memory_inbox.py" in argv and "--json" in argv
    assert "--marker" not in argv
    assert loop.check_argv(OWNER, "gateway/memory_inbox.py") is None


def test_the_loop_walks_the_ranks_the_router_gave_it(monkeypatch):
    top = Owner(
        skill="memory-profiling",
        category="software-engineering",
        checks=(
            Check(
                id="heap-diff",
                summary="",
                command="wa check run memory-profiling heap-diff -- BEFORE AFTER [--json]",
            ),
        ),
        also=("error-handling-design",),
    )
    monkeypatch.setattr(loop.route, "owner_for", lambda task: top)
    monkeypatch.setattr(
        loop.route,
        "route",
        lambda task: {
            "skills": [
                {"name": "memory-profiling", "checks": []},
                {
                    "name": "error-handling-design",
                    "checks": [
                        {
                            "id": "error-contract",
                            "summary": "",
                            "command": "wa check run error-handling-design error-contract --"
                            " problems SAMPLES.yaml [--json] | scan PATH... [--marker TEXT] [--json]",
                        }
                    ],
                },
            ]
        },
    )
    monkeypatch.setattr(
        loop.route, "brief", lambda name, budget=1200: {"markdown": "the rule"}
    )

    outcome = loop.run(
        FINDING,
        repair=FakeRepair(),
        judge=_judge((True, "lane: clean")),
        gate_run=lambda root, base: (True, "ok"),
    )

    assert outcome.skill == "error-handling-design"
    assert outcome.state == loop.GREEN


def test_a_shipped_check_runs_through_the_framework_cli():
    owner = Owner(
        skill="error-handling-design",
        category="software-design",
        checks=(
            Check(
                id="error-contract",
                summary="",
                command="wa check run error-handling-design error-contract --"
                " problems SAMPLES.yaml [--json] | scan PATH... [--marker TEXT] [--json]",
            ),
        ),
    )
    argv = loop.check_argv(owner, "gateway/memory_inbox.py")

    assert argv is not None
    assert argv[1].endswith("scripts/wa")
    assert argv[2:7] == [
        "check",
        "run",
        "error-handling-design",
        "error-contract",
        "--",
    ]
    assert argv[7:] == ["scan", "gateway/memory_inbox.py", "--json"]


def test_a_repair_that_trades_one_finding_for_another_is_not_accepted(monkeypatch):
    seen = {}

    def judge(finding, owner, root, before):
        seen["before"] = before
        return False, "lane: gateway/memory_inbox.py:103 F841"

    baseline = (
        FINDING,
        Finding(
            rule="F821", path="other.py", line=2, scope="g", detail="x", remedy="y"
        ),
    )
    outcome = loop.run(
        FINDING,
        repair=FakeRepair(),
        judge=judge,
        gate_run=lambda root, base: (True, "ok"),
        baseline=baseline,
        attempts=1,
    )

    assert outcome.state == loop.ESCALATED
    assert seen["before"] == {
        ("BLE001", "gateway/memory_inbox.py"),
        ("F821", "other.py"),
    }
    assert "F841" in outcome.evidence
