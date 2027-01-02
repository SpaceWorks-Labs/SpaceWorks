"""Decision 975 (JOIN-B): literal export classification of tests (quizzes).

* `FormVersion` and `Quiz` are the space's own configuration (a test's schema carries its answer key); they travel
  with the space. `created_by` is authorship only (SET_NULL).
* `QuizAttempt` is a member's own attempt on their membership: `answers` is scoped-PII text of free answers, so
  readable exports redact it like other custom answers (`CUSTOM_ANSWER_FIELDS`) and the portable archive carries it.
  The data subject is the membership's user; `graded_by` is the grading staff member (authorship, SET_NULL).
"""
from .types import TenantPredicate as P

FIELDS = {
    "forms_quiz.FormVersion": "id makerspace form_key revision schema created_by created_at",
    "forms_quiz.Quiz": "id makerspace title description schema revision created_by archived_at created_at updated_at",
    "forms_quiz.QuizAttempt": "id makerspace quiz membership number quiz_revision operation_id operation_digest answers result status "
                              "submitted_at graded_at graded_by",
}
DATASETS = {
    "forms_quiz.FormVersion": ("members/test_versions.csv", P(("makerspace",))),
    "forms_quiz.Quiz": ("members/tests.csv", P(("makerspace",))),
    "forms_quiz.QuizAttempt": ("members/test_attempts.csv", P(("makerspace",))),
}
CUSTOM_ANSWER_FIELDS = frozenset({("forms_quiz.QuizAttempt", "answers")})
SUBJECT_PATHS = {"forms_quiz.QuizAttempt": ("membership__user",)}
RELATIONAL_USER_FIELDS = frozenset({
    ("forms_quiz.FormVersion", "created_by"),
    ("forms_quiz.Quiz", "created_by"),
    ("forms_quiz.QuizAttempt", "graded_by"),
})
# Form schemas hold stable question ids and the answer key; a verdict holds those ids and counts. Neither names a row or
# a person, so they are not reference-bearing JSON (the guard demands every JSON field be declared one way or the other).
NON_REFERENCE_JSON_FIELDS = frozenset({
    ("forms_quiz.FormVersion", "schema"),
    ("forms_quiz.Quiz", "schema"),
    ("forms_quiz.QuizAttempt", "result"),
})
