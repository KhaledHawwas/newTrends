# Course Eligibility Inference System

A Neo4j-backed academic advising and course eligibility inference engine with a Streamlit web interface. Given a student ID, the system evaluates all courses against parameterized Cypher inference rules (`IR-01` through `IR-06`) to determine eligibility, missing transitive prerequisites, retake opportunities, level restrictions, and GPA-based semester credit limits.

## Graph Model

- **Nodes**
  - `(:Student {id, name, gpa, level})`
  - `(:Course {code, name, credits, level})`
- **Relationships**
  - `(:Course)-[:REQUIRES]->(:Course)` — course to its prerequisite
  - `(:Student)-[:COMPLETED {grade}]->(:Course)` — completed course with integer `grade` (`0–100`)

## Inference Rules

| ID | IF | THEN |
| --- | --- | --- |
| **IR-01** | Student completed the course with `grade >= 60` | `ALREADY_PASSED` — `"Already completed with grade X"` |
| **IR-02** | Course has direct or transitive (`REQUIRES*`) prerequisites not passed | `REJECTED` — lists missing prerequisite codes |
| **IR-03** | Not already passed AND all transitive prerequisites are passed | `ELIGIBLE` — `"All prerequisites satisfied"` |
| **IR-04** | Student completed the course with `grade < 60` | `ELIGIBLE` (retake) — `"Previously failed with grade X"` |
| **IR-05** | `course.level > student.level * 100 + 100` | `REJECTED` — `"Course level too high for student level"` |
| **IR-06** | Selected courses total credits exceed `18` (`gpa >= 3.0`) or `15` (`gpa < 3.0`) | `WARNING` with total credits and allowed maximum |

Status priority when a course triggers multiple rules: `ALREADY_PASSED > REJECTED > ELIGIBLE`.

## Setup

1. **Start Neo4j** and ensure the graph is loaded (20 `Student` nodes, 40 `Course` nodes, 48 `REQUIRES` relationships, 150 `COMPLETED` relationships).
   - If you have a graph load script from Phase 1, run it against your Neo4j instance before running the engine or UI.
2. **Create `.env`** from `.env.example`:
   ```bash
   cp .env.example .env
   ```
   Fill in `NEO4J_URI`, `NEO4J_USER`, and `NEO4J_PASSWORD`.
3. **Create a virtual environment and install dependencies**:
   ```bash
   python -m venv .venv
   .\.venv\Scripts\activate
   pip install -r requirements.txt
   ```
4. **Run tests**:
   ```bash
   python -m pytest
   ```
5. **Run the Streamlit app**:
   ```bash
   streamlit run app.py
   ```

## Known Limits

- **No schedule clashes:** Time-slot, room, or exam conflicts between selected courses are not modeled or checked.
- **Simple grade threshold:** A single global `PASSING_GRADE = 60` in `src/config.py` applies to all courses; course-specific minimum grade requirements (e.g., `>= 70` for major core courses) are not supported.
- **Level rule is approximate:** `IR-05` uses a uniform `student.level * 100 + 100` cutoff and does not account for departmental exceptions or instructor overrides.
