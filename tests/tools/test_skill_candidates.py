"""Repeated work is found by counting, not by asking a model."""

from tools.skill_candidates import (
    Candidate,
    Step,
    describe,
    find_candidates,
    signature,
    suggest_name,
)


def _step(request, *tools):
    return Step(request=request, tools=tuple(tools))


BROWSE = ("browser", "read_page", "write_file")


def test_a_sequence_that_ran_three_times_is_a_candidate():
    steps = [_step("check the site", *BROWSE) for _ in range(3)]
    found = find_candidates(steps)
    assert found
    assert found[0].tools == BROWSE
    assert found[0].count == 3


def test_twice_is_below_the_default_bar():
    steps = [_step("check the site", *BROWSE) for _ in range(2)]
    assert find_candidates(steps) == []


def test_a_min_count_can_lower_the_bar():
    steps = [_step("check the site", *BROWSE) for _ in range(2)]
    assert find_candidates(steps, min_count=2)[0].count == 2


def test_different_tools_do_not_merge_into_one_candidate():
    """Two different one-turn sequences, twice each, are not one sequence that ran four times."""
    steps = [
        _step("a", "browser", "read_page"),
        _step("b", "terminal", "write_file"),
        _step("c", "browser", "read_page"),
        _step("d", "terminal", "write_file"),
    ]
    assert find_candidates(steps) == []
    found = find_candidates(steps, min_count=2)
    assert all(candidate.count == 2 for candidate in found)
    assert ("browser", "read_page", "terminal", "write_file") in [c.tools for c in found]
    assert not any(c.count == 4 for c in found)


def test_a_two_turn_workflow_is_found_as_one_candidate():
    steps = []
    for _ in range(3):
        steps.append(_step("pull the numbers", "terminal"))
        steps.append(_step("write it up", "write_file"))
    found = find_candidates(steps)
    assert found[0].tools == ("terminal", "write_file")
    assert found[0].count == 3


def test_the_longer_sequence_wins_over_the_step_inside_it():
    steps = []
    for _ in range(3):
        steps.append(_step("pull the numbers", "terminal"))
        steps.append(_step("write it up", "write_file"))
    found = find_candidates(steps)
    assert len(found) == 1
    assert found[0].tools == ("terminal", "write_file")


def test_the_last_request_is_kept_as_the_example():
    steps = [_step(f"check site {i}", *BROWSE) for i in range(4)]
    top = find_candidates(steps)[0]
    # The same turn four times also makes a two-turn workflow three times; the longer one wins.
    assert top.tools == BROWSE * 2
    assert top.request == "check site 2"
    assert top.first_index == 0
    assert top.last_index == 2


def test_steps_with_no_tools_are_skipped():
    steps = [_step("just talking")] + [_step("check the site", *BROWSE) for _ in range(3)]
    found = find_candidates(steps)
    assert found[0].tools == BROWSE
    assert found[0].count == 3


def test_a_tool_name_loses_its_arguments_and_case():
    assert signature(["Browser(click)", " READ_PAGE ", ""]) == ("browser", "read_page")


def test_the_suggested_name_is_a_slug():
    assert suggest_name(["Browser(click)", "read_page", "write_file"]) == "browser-read-page-write-file"
    assert suggest_name([]) == "workflow"


def test_a_candidate_describes_itself_in_one_line():
    candidate = Candidate(tools=("terminal", "write_file"), count=4, first_index=0, last_index=9, request="pull the numbers")
    assert describe(candidate) == "terminal -> write_file x4 (last: pull the numbers)"
    assert candidate.name == "terminal-write-file"
    assert candidate.weight == 8
