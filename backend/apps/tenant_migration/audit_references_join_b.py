"""Decision 975 (JOIN-B) audit meta ids: tests and attempts travel with the space."""
from .audit_references_targets import AuditReference, AuditReferenceDisposition

R = AuditReferenceDisposition.REMAP
QUIZ, ATTEMPT = "forms_quiz.Quiz", "forms_quiz.QuizAttempt"

EDGES = {
    ("machine.required_quiz_changed", "from_quiz_id"): AuditReference(R, QUIZ),
    ("machine.required_quiz_changed", "to_quiz_id"): AuditReference(R, QUIZ),
    ("quiz.attempt_submitted", "quiz_id"): AuditReference(R, QUIZ),
    ("quiz.attempt_graded", "quiz_id"): AuditReference(R, QUIZ),
    ("quiz.attempt_graded", "attempt_id"): AuditReference(R, ATTEMPT),
}
