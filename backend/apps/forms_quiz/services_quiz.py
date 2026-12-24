"""Staff side of tests: create, edit (with an immutable version per save), archive. All audited.

Staff with `manage_members` in the space may build tests while `membership.quizzes` is enabled.
"""
from copy import deepcopy

from django.core.exceptions import ValidationError as SchemaError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit.services import record
from apps.forms_schema import validate_form_schema
from apps.forms_schema.diff import diff_schemas
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.membership_features import require_membership_feature_locked
from .models import FormVersion, Quiz

MANAGE = rbac.Action.MANAGE_MEMBERS
FEATURE = "quizzes"


class QuizInUse(APIException):
    status_code = 409
    default_code = "quiz_required_by_machine"

    def __init__(self):
        super().__init__({"code": self.default_code,
                          "detail": gettext("Remove this test from machine access requirements first.")})


def can_manage(actor, makerspace_id):
    return rbac.can(actor, MANAGE, makerspace_id)


def _schema(raw, revision):
    if not isinstance(raw, dict):
        raise ValidationError({"schema": gettext("Send the test as a form schema.")})
    candidate = {**deepcopy(raw), "schema_version": 2, "revision": revision}
    candidate.setdefault("form_id", "quiz")
    try:
        return validate_form_schema(candidate, context="quiz")
    except SchemaError as exc:
        raise ValidationError({"schema": " ".join(exc.messages),
                               "code": getattr(exc, "code", None) or "invalid_form_schema"}) from exc


def _snapshot(quiz, actor):
    FormVersion.objects.create(makerspace=quiz.makerspace, form_key=quiz.form_key, revision=quiz.revision,
                               schema=quiz.schema, created_by=actor)


def _locked_space(actor, makerspace):
    space = require_membership_feature_locked(makerspace, FEATURE)
    if not can_manage(actor, space.pk):
        raise PermissionDenied()
    require_space_wide(actor, space.pk, MANAGE)  # decision 2296: every unit takes the space's tests
    return space


@transaction.atomic
def create_quiz(actor, makerspace, *, title, description="", schema):
    space = _locked_space(actor, makerspace)
    quiz = Quiz.objects.create(makerspace=space, title=title, description=description, revision=1,
                               schema=_schema(schema, 1), created_by=actor)
    _snapshot(quiz, actor)
    record(actor, "quiz.created", makerspace=space, target=quiz, meta={"revision": 1})
    return quiz


@transaction.atomic
def update_quiz(actor, quiz, *, title=None, description=None, schema=None):
    space = _locked_space(actor, quiz.makerspace_id)
    quiz = Quiz.objects.select_for_update().get(pk=quiz.pk, makerspace=space)
    changed, meta = [], {}
    if title is not None and title != quiz.title:
        quiz.title = title
        changed.append("title")
    if description is not None and description != quiz.description:
        quiz.description = description
        changed.append("description")
    if schema is not None:
        fresh = _schema(schema, quiz.revision + 1)
        previous = {**quiz.schema, "revision": fresh["revision"]}
        if fresh != previous:
            diff = diff_schemas(previous, fresh)
            quiz.schema, quiz.revision = fresh, quiz.revision + 1
            changed.append("schema")
            meta = {"revision": quiz.revision, "diff": diff["summary"]}
    if not changed:
        return quiz
    quiz.save()
    if "schema" in changed:
        _snapshot(quiz, actor)
    record(actor, "quiz.updated", makerspace=space, target=quiz, meta={"changed": changed, **meta})
    return quiz


@transaction.atomic
def set_archived(actor, quiz, archived):
    from apps.machines.models import Machine

    space = _locked_space(actor, quiz.makerspace_id)
    quiz = Quiz.objects.select_for_update().get(pk=quiz.pk, makerspace=space)
    if (quiz.archived_at is not None) == archived:
        return quiz
    if archived and Machine.objects.filter(makerspace=space, required_quiz=quiz).exists():
        raise QuizInUse()
    quiz.archived_at = timezone.now() if archived else None
    quiz.save(update_fields=["archived_at", "updated_at"])
    record(actor, "quiz.archived" if archived else "quiz.restored", makerspace=space, target=quiz)
    return quiz


def version_diff(quiz, old_revision, new_revision):
    rows = {v.revision: v.schema for v in FormVersion.objects.filter(
        makerspace=quiz.makerspace, form_key=quiz.form_key, revision__in=[old_revision, new_revision])}
    if old_revision not in rows or new_revision not in rows:
        return None
    return diff_schemas(rows[old_revision], rows[new_revision])
