"""Streamlit UI for the Neo4j Course Eligibility Inference System."""

import streamlit as st

from src.db import DatabaseConnectionError, get_driver
from src.engine import (
    EmptySelectionError,
    InvalidInputError,
    StudentNotFoundError,
    check_credit_limit,
    check_student,
    get_prerequisite_chains,
    get_student_summary,
)

SAMPLE_STUDENTS = {
    "Select a sample student...": "",
    "S001 — Avery Chen (Eligible / High GPA 3.8)": "S001",
    "S002 — Jordan Patel (Blocked 2 levels back)": "S002",
    "S004 — Taylor Kim (Retake / Low GPA 2.1)": "S004",
    "S006 — Casey Brown (Level 1 restriction)": "S006",
}


@st.cache_resource
def get_app_driver():
    """Cache a single Neo4j driver across Streamlit reruns."""
    return get_driver()


def _init_session_state() -> None:
    defaults = {
        "student_id_input": "",
        "checked_student_id": None,
        "student_summary": None,
        "course_results": None,
        "selected_courses": [],
        "ui_error": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _on_sample_select() -> None:
    choice = st.session_state.get("sample_student_choice", "Select a sample student...")
    selected_id = SAMPLE_STUDENTS.get(choice, "")
    if selected_id:
        st.session_state["student_id_input"] = selected_id


def _render_sidebar(driver, db_error: str | None) -> None:
    with st.sidebar:
        st.header("Connection Status")
        if db_error:
            st.error(f"Disconnected: {db_error}")
        else:
            st.success("Connected to Neo4j")

        st.header("Sample Students")
        st.selectbox(
            "Quick-fill an edge case:",
            options=list(SAMPLE_STUDENTS.keys()),
            key="sample_student_choice",
            on_change=_on_sample_select,
        )

        st.header("Inference Rules")
        st.markdown(
            """
            - **IR-01 Already Passed:** Completed with grade >= 60.
            - **IR-02 Missing Prerequisites:** Direct or transitive (`REQUIRES*`) prerequisites not passed.
            - **IR-03 Eligible:** Not passed yet and all prerequisites satisfied.
            - **IR-04 Retake:** Previously failed (grade < 60), eligible to retake.
            - **IR-05 Level Restriction:** Course level > `student.level * 100 + 100`.
            - **IR-06 Credit Limit:** Max 18 credits if GPA >= 3.0, else 15 credits.
            """
        )


def _format_eligible_reason(reasons: list[str]) -> str:
    formatted = []
    for reason in reasons:
        if reason.startswith("Previously failed"):
            formatted.append(f"RETAKE — {reason}")
        else:
            formatted.append(reason)
    return "; ".join(formatted)


def main() -> None:
    st.set_page_config(page_title="Course Eligibility Advisor", layout="wide")
    _init_session_state()

    st.title("Course Eligibility Inference System")
    st.write(
        "Check which courses a student is eligible to take based on Neo4j "
        "prerequisite chains, completed grades, course levels, and GPA credit limits."
    )

    driver = None
    db_error = None
    try:
        driver = get_app_driver()
    except DatabaseConnectionError as exc:
        db_error = str(exc)

    _render_sidebar(driver, db_error)

    col_input, col_btn = st.columns([3, 1], vertical_alignment="bottom")
    with col_input:
        st.text_input(
            "Student ID",
            key="student_id_input",
            placeholder="Enter student ID (e.g., S001)",
        )
    with col_btn:
        check_clicked = st.button("Check eligibility", type="primary", use_container_width=True)

    if check_clicked:
        st.session_state["ui_error"] = None
        if driver is None:
            st.session_state["ui_error"] = db_error or "Neo4j database is not reachable."
        else:
            try:
                raw_id = st.session_state["student_id_input"]
                summary = get_student_summary(raw_id, driver=driver)
                results = check_student(raw_id, driver=driver)
                st.session_state["checked_student_id"] = summary["id"]
                st.session_state["student_summary"] = summary
                st.session_state["course_results"] = results
                st.session_state["selected_courses"] = []
            except (InvalidInputError, StudentNotFoundError, DatabaseConnectionError) as exc:
                st.session_state["ui_error"] = str(exc)
                st.session_state["checked_student_id"] = None
                st.session_state["student_summary"] = None
                st.session_state["course_results"] = None
                st.session_state["selected_courses"] = []

    if st.session_state["ui_error"]:
        st.error(st.session_state["ui_error"])
        return

    summary = st.session_state["student_summary"]
    results = st.session_state["course_results"]
    if not summary or results is None:
        return

    # 4. Student summary card
    st.subheader(f"Student Summary: {summary['name']} ({summary['id']})")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("ID", summary["id"])
    c2.metric("GPA", f"{summary['gpa']:.2f}")
    c3.metric("Level", summary["level"])
    c4.metric("Passed Courses", summary["passed_count"])
    c5.metric("Credits Earned", summary["credits_earned"])

    eligible = [c for c in results if c["status"] == "ELIGIBLE"]
    rejected = [c for c in results if c["status"] == "REJECTED"]
    passed = [c for c in results if c["status"] == "ALREADY_PASSED"]

    # 5a. Eligible courses (green)
    st.subheader(f":green[Eligible Courses ({len(eligible)})]")
    if eligible:
        eligible_rows = [
            {
                "Code": c["code"],
                "Name": c["name"],
                "Credits": c["credits"],
                "Level": c["level"],
                "Reason": _format_eligible_reason(c["reasons"]),
            }
            for c in eligible
        ]
        st.dataframe(eligible_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No eligible courses found for this student.")

    # 6. Credit planner
    st.subheader("Credit Planner")
    eligible_options = {
        c["code"]: f"{c['code']} — {c['name']} ({c['credits']} cr)" for c in eligible
    }
    selected = st.multiselect(
        "Select eligible courses to plan your semester:",
        options=list(eligible_options.keys()),
        format_func=lambda code: eligible_options[code],
        key="selected_courses",
    )

    if driver is None:
        st.error(db_error or "Neo4j database is not reachable.")
    else:
        try:
            credit_check = check_credit_limit(summary["id"], selected, driver=driver)
            st.write(
                f"**Total Selected Credits:** {credit_check['total_credits']} / "
                f"{credit_check['max_credits']}"
            )
            if credit_check["exceeded"]:
                st.warning(credit_check["warning"])
            else:
                st.success(
                    f"Within credit limit ({credit_check['total_credits']} of "
                    f"{credit_check['max_credits']} allowed credits)."
                )
        except EmptySelectionError:
            st.info("Select one or more eligible courses above to check the credit limit.")
        except (StudentNotFoundError, InvalidInputError, DatabaseConnectionError) as exc:
            st.error(str(exc))

    # 5b. Rejected courses (red) + 7. "Why?" expander
    st.subheader(f":red[Rejected Courses ({len(rejected)})]")
    if rejected:
        rejected_rows = [
            {
                "Code": c["code"],
                "Name": c["name"],
                "Reasons": "; ".join(c["reasons"]),
            }
            for c in rejected
        ]
        st.dataframe(rejected_rows, use_container_width=True, hide_index=True)

        st.markdown("**Prerequisite Chains for Rejected Courses**")
        for c in rejected:
            with st.expander(f"Why? — {c['code']}: {c['name']}"):
                st.write(f"**Reasons:** {'; '.join(c['reasons'])}")
                if driver is not None:
                    try:
                        chains = get_prerequisite_chains(c["code"], driver=driver)
                        if chains:
                            st.write("**Prerequisite chain(s):**")
                            for chain in chains:
                                st.code(chain, language=None)
                        else:
                            st.write("No prerequisite chain (blocked by course level restriction).")
                    except (InvalidInputError, DatabaseConnectionError) as exc:
                        st.error(str(exc))
    else:
        st.info("No rejected courses.")

    # 5c. Already passed (grey, in a collapsed expander)
    with st.expander(f"Already Passed Courses ({len(passed)})", expanded=False):
        if passed:
            passed_grades = summary["passed_grades"]
            passed_rows = [
                {
                    "Code": c["code"],
                    "Name": c["name"],
                    "Grade": passed_grades.get(c["code"], "-"),
                }
                for c in passed
            ]
            st.dataframe(passed_rows, use_container_width=True, hide_index=True)
        else:
            st.write("No completed courses with a passing grade yet.")


if __name__ == "__main__":
    main()
