"""Scoped-PII field for test attempts (JOIN-B)."""


def forms_quiz_pii_fields(field):
    return (
        # JSON text of the member's answers to a test (free text included): no length bound.
        field("forms_quiz.QuizAttempt", "answers", "makerspace_id", None, "source", "none"),
    )
