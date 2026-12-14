"""Capability purge plan for `membership.quizzes` (JOIN-B; superadmin-only, previewed, audited).

Deletes tests, their attempts (encrypted answers included) and the immutable form versions of those tests.
Members and payments are never touched.
"""


def _delete(space, cursor):
    from django.core.exceptions import ValidationError
    from django.utils.translation import gettext

    from apps.forms_quiz.models import FormVersion, Quiz
    from apps.machines.models import Machine
    from .module_purge_collectors_single_model import _counts, _delete as delete
    if Machine.objects.filter(makerspace=space, required_quiz__isnull=False).exists():
        raise ValidationError(gettext("Remove the machine test requirements before purging tests."))
    versions, v_labels = delete(FormVersion.objects.filter(makerspace=space, form_key__startswith="quiz:"))
    quizzes, q_labels = delete(Quiz.objects.filter(makerspace=space))
    return _counts(model_labels=v_labels | q_labels, form_versions=versions, quizzes=quizzes)


def _preview(space):
    from apps.forms_quiz.models import FormVersion, Quiz, QuizAttempt
    return {"quizzes": Quiz.objects.filter(makerspace=space).count(),
            "quiz_attempts": QuizAttempt.objects.filter(makerspace=space).count(),
            "form_versions": FormVersion.objects.filter(makerspace=space, form_key__startswith="quiz:").count()}


def plans(plan):
    return (
        plan("membership.quizzes", "Tests, every attempt with its encrypted answers, and the version history of "
             "those tests. Members and payments stay.", _delete, _preview),
    )
