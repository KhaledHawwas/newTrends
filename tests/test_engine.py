"""Tests for the Neo4j course eligibility inference engine."""

import pytest

from src.db import DatabaseConnectionError, get_driver
from src.engine import (
    EmptySelectionError,
    InvalidInputError,
    StudentNotFoundError,
    check_credit_limit,
    check_student,
    decide_status,
    get_prerequisite_chains,
    get_student_summary,
)


@pytest.fixture(scope="module")
def driver():
    drv = get_driver()
    yield drv
    drv.close()


def _by_code(results: list[dict]) -> dict[str, dict]:
    return {item["code"]: item for item in results}


def test_decide_status_priority():
    assert decide_status([{"status": "ELIGIBLE", "reason": "ok"}]) == "ELIGIBLE"
    assert (
        decide_status(
            [
                {"status": "ELIGIBLE", "reason": "ok"},
                {"status": "REJECTED", "reason": "blocked"},
            ]
        )
        == "REJECTED"
    )
    assert (
        decide_status(
            [
                {"status": "ELIGIBLE", "reason": "ok"},
                {"status": "REJECTED", "reason": "blocked"},
                {"status": "ALREADY_PASSED", "reason": "passed"},
            ]
        )
        == "ALREADY_PASSED"
    )


def test_student_blocked_by_transitive_prerequisite_two_levels_back(driver):
    # S002 (Jordan Patel) passed CS102 (direct prereq of CS201) but not CS101 (2 levels back).
    courses = _by_code(check_student("S002", driver=driver))
    assert len(courses) == 40

    cs201 = courses["CS201"]
    assert cs201["status"] == "REJECTED"
    assert any("Missing prerequisites:" in r and "CS101" in r for r in cs201["reasons"])


def test_student_eligible_and_already_passed(driver):
    # S001 (Avery Chen, level 4, gpa 3.8) is eligible for BI403 and already passed CS101.
    courses = _by_code(check_student("S001", driver=driver))

    bi403 = courses["BI403"]
    assert bi403["status"] == "ELIGIBLE"
    assert "All prerequisites satisfied" in bi403["reasons"]

    cs101 = courses["CS101"]
    assert cs101["status"] == "ALREADY_PASSED"
    assert any(r.startswith("Already completed with grade ") for r in cs101["reasons"])


def test_student_retake_failed_course(driver):
    # S004 (Taylor Kim) previously failed CS101 with grade 48.
    courses = _by_code(check_student("S004", driver=driver))

    cs101 = courses["CS101"]
    assert cs101["status"] == "ELIGIBLE"
    assert "Previously failed with grade 48" in cs101["reasons"]


def test_student_level_restriction(driver):
    # S006 (Casey Brown, level 1) cannot take 300-level course BI201 (300 > 1*100 + 100).
    courses = _by_code(check_student("S006", driver=driver))

    bi201 = courses["BI201"]
    assert bi201["status"] == "REJECTED"
    assert "Course level too high for student level" in bi201["reasons"]


def test_credit_limit_over_and_under(driver):
    # S004 has gpa 2.1 (< 3.0) -> max 15 credits; 18 selected credits triggers warning.
    over_low_gpa = check_credit_limit(
        "S004", ["BI101", "BI102", "BI201", "BI202", "BI203"], driver=driver
    )
    assert over_low_gpa["total_credits"] == 18
    assert over_low_gpa["max_credits"] == 15
    assert over_low_gpa["exceeded"] is True
    assert over_low_gpa["warning"] is not None
    assert "18" in over_low_gpa["warning"]
    assert "15" in over_low_gpa["warning"]

    # S001 has gpa 3.8 (>= 3.0) -> max 18 credits; 18 is allowed, 22 exceeds.
    within_high_gpa = check_credit_limit(
        "S001", ["BI101", "BI102", "BI201", "BI202", "BI203"], driver=driver
    )
    assert within_high_gpa["total_credits"] == 18
    assert within_high_gpa["max_credits"] == 18
    assert within_high_gpa["exceeded"] is False
    assert within_high_gpa["warning"] is None

    over_high_gpa = check_credit_limit(
        "S001", ["BI101", "BI102", "BI201", "BI202", "BI203", "BI301"], driver=driver
    )
    assert over_high_gpa["total_credits"] == 22
    assert over_high_gpa["max_credits"] == 18
    assert over_high_gpa["exceeded"] is True
    assert over_high_gpa["warning"] is not None


def test_student_id_normalization(driver):
    lower = _by_code(check_student("s001", driver=driver))
    padded = _by_code(check_student(" s001 ", driver=driver))
    assert lower["BI403"]["status"] == "ELIGIBLE"
    assert padded["BI403"]["status"] == "ELIGIBLE"


def test_empty_input_and_empty_selection_raise(driver):
    with pytest.raises(InvalidInputError):
        check_student("   ", driver=driver)

    with pytest.raises(EmptySelectionError):
        check_credit_limit("S001", [], driver=driver)


def test_student_summary_and_prerequisite_chains(driver):
    summary = get_student_summary(" s001 ", driver=driver)
    assert summary["id"] == "S001"
    assert summary["passed_count"] > 0
    assert summary["credits_earned"] > 0

    chains = get_prerequisite_chains("CS201", driver=driver)
    assert any("CS201 -> CS102 -> CS101" in chain for chain in chains)


def test_unknown_student_raises(driver):
    with pytest.raises(StudentNotFoundError):
        check_student("S999", driver=driver)

    with pytest.raises(StudentNotFoundError):
        check_credit_limit("S999", ["CS101"], driver=driver)


def test_connection_failure_raises_clear_error(monkeypatch):
    monkeypatch.setenv("NEO4J_URI", "neo4j://127.0.0.1:7999")
    with pytest.raises(DatabaseConnectionError, match="Could not connect to Neo4j"):
        get_driver()
