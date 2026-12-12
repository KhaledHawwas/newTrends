"""Course eligibility inference engine."""

from neo4j.exceptions import Neo4jError, ServiceUnavailable

from src.config import (
    GPA_CREDIT_THRESHOLD,
    LEVEL_STEP_LIMIT,
    MAX_CREDITS_HIGH_GPA,
    MAX_CREDITS_LOW_GPA,
    PASSING_GRADE,
)
from src.db import DatabaseConnectionError, get_cached_driver, get_database_name
from src.rules import (
    IR_01_ALREADY_PASSED,
    IR_02_MISSING_PREREQUISITES,
    IR_03_ELIGIBLE,
    IR_04_RETAKE,
    IR_05_LEVEL_RESTRICTION,
    IR_06_CREDIT_LIMIT,
)

STATUS_PRIORITY = {
    "ALREADY_PASSED": 3,
    "REJECTED": 2,
    "ELIGIBLE": 1,
}


class StudentNotFoundError(LookupError):
    """Raised when a requested student ID does not exist in the graph."""


class InvalidInputError(ValueError):
    """Raised when user-supplied input (such as student ID) is empty or invalid."""


class EmptySelectionError(InvalidInputError):
    """Raised when no courses are selected for a credit-limit check."""


def normalize_student_id(student_id: str) -> str:
    """Strip whitespace and uppercase a student ID, raising InvalidInputError if empty."""
    if not isinstance(student_id, str) or not student_id.strip():
        raise InvalidInputError("Please enter a student ID (for example, S001).")
    return student_id.strip().upper()


def decide_status(findings: list[dict]) -> str:
    """Choose final course status from rule findings by priority.

    Priority: ALREADY_PASSED > REJECTED > ELIGIBLE.
    """
    if not findings:
        return "REJECTED"

    best_status = "ELIGIBLE"
    best_rank = 0
    for finding in findings:
        status = finding["status"]
        rank = STATUS_PRIORITY.get(status, 0)
        if rank > best_rank:
            best_rank = rank
            best_status = status
    return best_status


def _ensure_student_exists(session, student_id: str) -> None:
    """Raise StudentNotFoundError if no Student node matches student_id."""
    record = session.run(
        "MATCH (s:Student {id: $student_id}) RETURN s.id AS id",
        student_id=student_id,
    ).single()
    if record is None:
        raise StudentNotFoundError(f"Student '{student_id}' was not found.")


def _run_rule(session, query: str, status: str, findings_by_code: dict[str, list[dict]], **params) -> None:
    """Execute a rule query and append its (status, reason) findings per course."""
    for row in session.run(query, **params):
        code = row["code"]
        if code in findings_by_code:
            findings_by_code[code].append({"status": status, "reason": row["reason"]})


def check_student(student_id: str, driver=None) -> list[dict]:
    """Evaluate all courses for a student and return status + reasons per course."""
    normalized_id = normalize_student_id(student_id)
    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            _ensure_student_exists(session, normalized_id)

            courses = session.run(
                "MATCH (c:Course) "
                "RETURN c.code AS code, c.name AS name, c.credits AS credits, c.level AS level "
                "ORDER BY c.code"
            ).data()

            findings_by_code: dict[str, list[dict]] = {c["code"]: [] for c in courses}

            rule_specs = [
                (IR_01_ALREADY_PASSED, "ALREADY_PASSED", {"student_id": normalized_id, "passing_grade": PASSING_GRADE}),
                (IR_02_MISSING_PREREQUISITES, "REJECTED", {"student_id": normalized_id, "passing_grade": PASSING_GRADE}),
                (IR_03_ELIGIBLE, "ELIGIBLE", {"student_id": normalized_id, "passing_grade": PASSING_GRADE}),
                (IR_04_RETAKE, "ELIGIBLE", {"student_id": normalized_id, "passing_grade": PASSING_GRADE}),
                (
                    IR_05_LEVEL_RESTRICTION,
                    "REJECTED",
                    {"student_id": normalized_id, "level_step_limit": LEVEL_STEP_LIMIT},
                ),
            ]
            for query, status, params in rule_specs:
                _run_rule(session, query, status, findings_by_code, **params)

            results = []
            for course in courses:
                code = course["code"]
                findings = findings_by_code[code]
                results.append(
                    {
                        "code": code,
                        "name": course["name"],
                        "credits": course["credits"],
                        "level": course["level"],
                        "status": decide_status(findings),
                        "reasons": [f["reason"] for f in findings],
                    }
                )
            return results
    except (StudentNotFoundError, InvalidInputError):
        raise
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(
            f"Neo4j query failed while checking student '{normalized_id}': {exc}"
        ) from exc


def check_credit_limit(student_id: str, selected_codes: list[str], driver=None) -> dict:
    """Check whether selected course codes exceed the student's GPA-based credit limit."""
    normalized_id = normalize_student_id(student_id)
    codes = [c.strip().upper() for c in (selected_codes or []) if isinstance(c, str) and c.strip()]
    if not codes:
        raise EmptySelectionError("Select at least one course to check the credit limit.")

    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            _ensure_student_exists(session, normalized_id)
            row = session.run(
                IR_06_CREDIT_LIMIT,
                student_id=normalized_id,
                selected_codes=codes,
                gpa_threshold=GPA_CREDIT_THRESHOLD,
                max_high=MAX_CREDITS_HIGH_GPA,
                max_low=MAX_CREDITS_LOW_GPA,
            ).single()
            return {
                "total_credits": row["total_credits"],
                "max_credits": row["max_credits"],
                "exceeded": bool(row["exceeded"]),
                "warning": row["warning"],
            }
    except (StudentNotFoundError, InvalidInputError):
        raise
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(
            f"Neo4j query failed while checking credit limit for '{normalized_id}': {exc}"
        ) from exc


def get_student_summary(student_id: str, driver=None) -> dict:
    """Return profile details, passed course count, credits earned, and passed grades."""
    normalized_id = normalize_student_id(student_id)
    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            _ensure_student_exists(session, normalized_id)
            student = session.run(
                "MATCH (s:Student {id: $student_id}) "
                "RETURN s.id AS id, s.name AS name, s.gpa AS gpa, s.level AS level",
                student_id=normalized_id,
            ).single()
            passed_rows = session.run(
                "MATCH (s:Student {id: $student_id})-[comp:COMPLETED]->(c:Course) "
                "WHERE comp.grade >= $passing_grade "
                "WITH c, max(comp.grade) AS grade "
                "RETURN c.code AS code, c.credits AS credits, grade",
                student_id=normalized_id,
                passing_grade=PASSING_GRADE,
            ).data()
            return {
                "id": student["id"],
                "name": student["name"],
                "gpa": student["gpa"],
                "level": student["level"],
                "passed_count": len(passed_rows),
                "credits_earned": sum(row["credits"] for row in passed_rows),
                "passed_grades": {row["code"]: row["grade"] for row in passed_rows},
            }
    except (StudentNotFoundError, InvalidInputError):
        raise
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(
            f"Neo4j query failed while loading summary for '{normalized_id}': {exc}"
        ) from exc


def get_prerequisite_chains(course_code: str, driver=None) -> list[str]:
    """Return full REQUIRES* prerequisite chains for a course as arrow-separated strings."""
    if not isinstance(course_code, str) or not course_code.strip():
        raise InvalidInputError("Course code cannot be empty.")

    normalized_code = course_code.strip().upper()
    active_driver = driver if driver is not None else get_cached_driver()
    db_name = get_database_name()

    try:
        with active_driver.session(database=db_name) as session:
            rows = session.run(
                "MATCH path = (c:Course {code: $course_code})-[:REQUIRES*1..]->(prereq:Course) "
                "WHERE NOT (prereq)-[:REQUIRES]->(:Course) "
                "RETURN [n IN nodes(path) | n.code] AS chain",
                course_code=normalized_code,
            ).data()
            chains = [" -> ".join(row["chain"]) for row in rows]
            return sorted(set(chains))
    except (ServiceUnavailable, Neo4jError, OSError) as exc:
        raise DatabaseConnectionError(
            f"Neo4j query failed while loading prerequisites for '{normalized_code}': {exc}"
        ) from exc
