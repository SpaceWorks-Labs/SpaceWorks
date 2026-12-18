"""Member side of tests: take an attempt, and staff grading of open answers. Every write is audited.

A pass is a recorded result. A configured machine prerequisite can require it alongside ordinary machine access.

Concurrency: the membership row is locked for the whole submit, so two simultaneous submits cannot both read
"attempt 2 of 3" and both write attempt 3. An attempt is graded against the `FormVersion` of the revision the member
received, never the live schema, so editing a test mid-way cannot rewrite what a taker was asked.
"""
import json

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.accounts.account_kind_guards import require_member_account
from apps.audit.services import record
from apps.forms_schema import validate_submission
from apps.forms_schema.quiz import apply_manual_scores, grade
from apps.makerspaces.member_unit_scope import require_member_in_scope
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import MakerspaceMembership
from .models import FormVersion, Quiz, QuizAttempt
from .services_quiz import MANAGE, can_manage

_STATUS = {"pending_review": QuizAttempt.Status.PENDING_REVIEW, "passed": QuizAttempt.Status.PASSED,
           "failed": QuizAttempt.Status.FAILED}


class QuizChanged(APIException):
    status_code = 409
    default_code = "quiz_changed"

    def __init__(self, current):
        super().__init__({"code": "quiz_changed", "current_revision": current, "detail": gettext(
            "This test was edited while you were taking it. Reload it and answer again; no attempt was used.")})


class AwaitingReview(APIException):
    status_code = 409
    default_code = "awaiting_review"

    def __init__(self):
        super().__init__({"code": self.default_code, "detail": gettext(
            "Your last attempt is waiting for staff to grade it.")})


def attempts_left(quiz, membership, *, used=None):
    limit = quiz.schema["quiz"]["max_attempts"]
    if limit is None:
        return None
    if used is None:
        used = QuizAttempt.objects.filter(quiz=quiz, membership=membership).count()
    return max(limit - used, 0)


@transaction.atomic
def submit_attempt(user, quiz, answers, revision=None, *, operation_id=None):
    require_member_account(user)
    space = require_membership_feature_locked(quiz.makerspace_id, "quizzes")
    quiz = Quiz.objects.select_for_update().filter(pk=quiz.pk, makerspace=space, archived_at__isnull=True).first()
    if quiz is None:
        raise NotFound()
    membership = MakerspaceMembership.objects.select_for_update().filter(
        makerspace=space, user=user, status="active").first()
    if membership is None or user.access_status != "active":
        raise NotFound()
    operation_digest = ""
    if operation_id:
        operation_digest = salted_hmac("forms_quiz.attempt",
            json.dumps([space.pk, quiz.pk, membership.pk, revision, answers], sort_keys=True),
            algorithm="sha256").hexdigest()
        previous = QuizAttempt.objects.filter(quiz=quiz, membership=membership, operation_id=operation_id).first()
        if previous:
            if previous.operation_digest != operation_digest:
                conflict = APIException({"code": "idempotency_conflict",
                                         "detail": gettext("This operation ID was already used.")})
                conflict.status_code = 409
                raise conflict
            return previous
    if QuizAttempt.objects.filter(quiz=quiz, membership=membership, status=QuizAttempt.Status.PENDING_REVIEW).exists():
        raise AwaitingReview()
    if revision is not None and revision != quiz.revision:
        raise QuizChanged(quiz.revision)  # FLOW-MEMBER: never grade answers to one revision against another's key
    if attempts_left(quiz, membership) == 0:
        raise ValidationError({"code": "attempts_exhausted", "detail": gettext("You have used every attempt.")})
    if QuizAttempt.objects.filter(quiz=quiz, membership=membership, status=QuizAttempt.Status.PASSED).exists():
        raise ValidationError({"code": "already_passed", "detail": gettext("You have already passed this test.")})
    checked = validate_submission(schema=quiz.schema, payload={"answers": answers}, context="quiz")
    snapshot = checked.snapshot
    result = grade(checked.schema, snapshot["answers"], set(checked.visible_question_ids))
    number = QuizAttempt.objects.filter(quiz=quiz, membership=membership).count() + 1
    attempt = QuizAttempt(makerspace=space, quiz=quiz, membership=membership, number=number,
                          quiz_revision=quiz.revision, result=result, status=_STATUS[result["status"]],
                          operation_id=operation_id, operation_digest=operation_digest,
                          answers=json.dumps(snapshot["answers"], ensure_ascii=False, sort_keys=True))
    attempt.save()
    record(user, "quiz.attempt_submitted", makerspace=space, target=attempt, meta={
        "quiz_id": quiz.pk, "number": number, "revision": quiz.revision, "status": attempt.status,
        "points": result["points"], "max_points": result["max_points"]})
    return attempt


def attempt_schema(attempt):
    """The schema the attempt was graded against (its own revision, not the live one)."""
    row = FormVersion.objects.filter(makerspace=attempt.makerspace, form_key=attempt.quiz.form_key,
                                     revision=attempt.quiz_revision).first()
    return row.schema if row else attempt.quiz.schema


@transaction.atomic
def grade_attempt(actor, attempt, scores):
    space = require_membership_feature_locked(attempt.makerspace_id, "quizzes")
    attempt = QuizAttempt.objects.select_for_update(of=("self",)).select_related("quiz", "makerspace", "membership").filter(
        pk=attempt.pk, makerspace=space, membership__makerspace=space, quiz__makerspace=space,
    ).first()
    if attempt is None:
        raise NotFound()
    if not can_manage(actor, space.pk):
        raise PermissionDenied()
    require_member_in_scope(actor, attempt.membership, MANAGE)
    if attempt.status != QuizAttempt.Status.PENDING_REVIEW:
        raise ValidationError({"code": "not_pending_review", "detail": gettext("This attempt is already graded.")})
    from django.core.exceptions import ValidationError as SchemaError
    try:
        result = apply_manual_scores(attempt_schema(attempt), attempt.result, scores)
    except SchemaError as exc:
        raise ValidationError({"code": exc.code or "invalid_grading", "detail": " ".join(exc.messages)}) from exc
    attempt.result, attempt.status = result, _STATUS[result["status"]]
    if not result["pending_ids"]:
        attempt.graded_at, attempt.graded_by = timezone.now(), actor
    attempt.save(update_fields=["result", "status", "graded_at", "graded_by"])
    record(actor, "quiz.attempt_graded", makerspace=space, target=attempt, meta={
        "quiz_id": attempt.quiz_id, "attempt_id": attempt.pk, "status": attempt.status,
        "points": result["points"], "graded_questions": sorted(scores)})
    return attempt


def readable_answers(attempt):
    return json.loads(attempt.answers) if attempt.answers else []
