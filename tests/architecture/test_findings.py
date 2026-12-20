"""The lane's findings are read as data, with the repository's own remedy attached.

The loop acts on what the blocking lane already reported, so the reading has to be exact: a
finding the repository waived is not a finding, a remedy comes from the rule table rather than
from the loop's opinion, and a body that is not a findings list is a lane error - never an empty
run that looks like a clean tree.
"""

import pytest

from architecture import findings


def test_the_remedy_is_the_rule_tables_own_text():
    assert "traceback" in findings.remedy("BLE001")
    assert "offset the growth" in findings.remedy("FILE_LINES")
    assert findings.remedy("NOT-A-RULE") == ""


def test_a_waived_finding_is_not_a_finding():
    parsed = findings.parse(
        [
            {"rule": "BLE001", "path": "a.py", "line": 3, "scope": "f", "detail": "x"},
            {
                "rule": "BLE001",
                "path": "b.py",
                "line": 4,
                "scope": "g",
                "detail": "y",
                "allowed_reason": "reviewed",
            },
        ]
    )

    assert [item.path for item in parsed] == ["a.py"]
    assert parsed[0].remedy


def test_the_task_names_the_rule_the_file_and_the_act():
    finding = findings.Finding(
        rule="BLE001",
        path="gateway/memory_inbox.py",
        line=103,
        scope="f",
        detail="blind `except Exception`",
        remedy="log the traceback",
    )
    assert finding.task().startswith("fix BLE001")
    assert "gateway/memory_inbox.py" in finding.task()
    assert finding.missing() is None


def test_a_finding_without_a_line_cannot_start_a_loop():
    finding = findings.Finding(
        rule="BLE001",
        path="a.py",
        line=0,
        scope="f",
        detail="x",
        remedy="log the traceback",
    )
    assert finding.missing() == "the finding names no line"


def test_a_body_that_is_not_a_list_is_a_lane_error():
    with pytest.raises(findings.LaneError):
        findings.parse({"findings": []})
