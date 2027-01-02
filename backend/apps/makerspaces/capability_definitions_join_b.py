"""JOIN-B (decisions 975/9, 975/14, 978): tests and quizzes on the form engine.

`membership.quizzes` -- staff build graded tests (answer key, points, pass mark, attempts limit, feedback, staff
grading of open answers); members take them. OFF by default; attempts and versions are kept when it is off. A pass
grants nothing (decision 978: no safety tests, no certification or induction link).
"""


def definitions(feature):
    return (
        feature("membership.quizzes", "membership", "Tests and quizzes",
                "Build graded tests with the form builder: correct answers, points, a pass mark, per-question "
                "feedback, an attempts limit and staff grading of open answers. Members take them and see the "
                "result you allow."),
    )
