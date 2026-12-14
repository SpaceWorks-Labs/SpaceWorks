"""Decision 975 (JOIN-B): tests (quizzes). Ids, counts and verdicts only; never a question, an answer or the key."""
from django.utils.translation import gettext_noop
from .presentation_catalog_types import P

ENTRIES = (
    P("quiz.created", gettext_noop("Test created"), ("revision",)),
    P("quiz.updated", gettext_noop("Test changed"), ()),
    P("quiz.archived", gettext_noop("Test archived"), ()),
    P("quiz.restored", gettext_noop("Test restored"), ()),
    P("quiz.attempt_submitted", gettext_noop("Test attempt submitted"),
      ("quiz_id", "number", "revision", "status", "points", "max_points")),
    P("quiz.attempt_graded", gettext_noop("Test attempt graded by staff"),
      ("quiz_id", "attempt_id", "status", "points", "graded_questions")),
    P("quiz.attempts_exported", gettext_noop("Test attempts exported"), ("row_count", "status")),
)
