"""Account-merge dispositions for decision 975 (JOIN-B): tests (quizzes)."""

from .merge_registry_types import KEEP_ON_SHELL as K, REPOINT as R

ROWS = (
    (R, "forms_quiz.Quiz", "created_by", "Mutable authorship; moves to the survivor."),
    (K, "forms_quiz.FormVersion", "created_by", "An immutable version snapshot; actor_ids_for follows the alias."),
    (K, "forms_quiz.QuizAttempt", "graded_by",
     "Grading is accountability history on the member's attempt; actor_ids_for follows the alias."),
)
