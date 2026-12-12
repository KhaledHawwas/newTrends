"""Parameterized Cypher inference rules (IR-01 through IR-06)."""

# IR-01: Find courses the student has already passed (grade >= passing grade).
IR_01_ALREADY_PASSED = """
MATCH (s:Student {id: $student_id})-[comp:COMPLETED]->(c:Course)
WHERE comp.grade >= $passing_grade
WITH c, max(comp.grade) AS best_grade
RETURN c.code AS code,
       'Already completed with grade ' + toString(best_grade) AS reason
"""

# IR-02: Find courses where any direct or transitive prerequisite (REQUIRES*) has not been passed.
IR_02_MISSING_PREREQUISITES = """
MATCH (s:Student {id: $student_id})
MATCH (c:Course)-[:REQUIRES*1..]->(prereq:Course)
WHERE NOT EXISTS {
    MATCH (s)-[comp:COMPLETED]->(prereq)
    WHERE comp.grade >= $passing_grade
}
WITH c, prereq
ORDER BY prereq.code
WITH c, collect(DISTINCT prereq.code) AS missing
RETURN c.code AS code,
       'Missing prerequisites: ' + reduce(
           acc = '', p IN missing | CASE WHEN acc = '' THEN p ELSE acc + ', ' + p END
       ) AS reason
"""

# IR-03: Find courses not yet passed where all direct and transitive prerequisites are passed.
IR_03_ELIGIBLE = """
MATCH (s:Student {id: $student_id}), (c:Course)
WHERE NOT EXISTS {
    MATCH (s)-[comp:COMPLETED]->(c)
    WHERE comp.grade >= $passing_grade
}
AND NOT EXISTS {
    MATCH (c)-[:REQUIRES*1..]->(prereq:Course)
    WHERE NOT EXISTS {
        MATCH (s)-[pcomp:COMPLETED]->(prereq)
        WHERE pcomp.grade >= $passing_grade
    }
}
RETURN c.code AS code,
       'All prerequisites satisfied' AS reason
"""

# IR-04: Find courses the student previously failed (highest grade < passing grade) for retake.
IR_04_RETAKE = """
MATCH (s:Student {id: $student_id})-[comp:COMPLETED]->(c:Course)
WITH c, max(comp.grade) AS best_grade
WHERE best_grade < $passing_grade
RETURN c.code AS code,
       'Previously failed with grade ' + toString(best_grade) AS reason
"""

# IR-05: Find courses whose level is more than 100 above the student's level * 100.
IR_05_LEVEL_RESTRICTION = """
MATCH (s:Student {id: $student_id}), (c:Course)
WHERE c.level > s.level * 100 + $level_step_limit
RETURN c.code AS code,
       'Course level too high for student level' AS reason
"""

# IR-06: Compute total credits for selected courses and check against GPA-based credit limit.
IR_06_CREDIT_LIMIT = """
MATCH (s:Student {id: $student_id})
OPTIONAL MATCH (c:Course)
WHERE c.code IN $selected_codes
WITH s, coalesce(sum(c.credits), 0) AS total_credits
WITH total_credits,
     CASE
         WHEN s.gpa >= $gpa_threshold THEN $max_high
         ELSE $max_low
     END AS max_credits
RETURN total_credits,
       max_credits,
       total_credits > max_credits AS exceeded,
       CASE
           WHEN total_credits > max_credits THEN
               'WARNING: Total credits (' + toString(total_credits) +
               ') exceed the allowed maximum of ' + toString(max_credits)
           ELSE null
       END AS warning
"""
