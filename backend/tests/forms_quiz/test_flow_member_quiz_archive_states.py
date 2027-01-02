"""FLOW-MEMBER (decision 1139): archive, restore and manual grading of a test in each state.

Archive and restore are idempotent (one audit entry per real change); grading still works on an archived test, so
an attempt submitted before the archive is never stranded in review.
"""
import pytest

from apps.audit.models import AuditLog
from apps.forms_quiz.models import Quiz, QuizAttempt
from tests.forms_quiz.test_quiz_endpoints import attempt, create, schema, url, world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True)]


def test_archive_and_restore_are_idempotent_and_audit_only_real_changes(world):  # noqa: F811
    space, admin, client, member, mclient = world
    quiz = create(client, space)
    path = url("admin-quiz-archive", space, quiz["id"])
    assert client.delete(path).status_code == 200  # restoring a live test: nothing changes
    assert AuditLog.objects.filter(makerspace=space, action="quiz.restored").count() == 0
    first = client.post(path)
    assert first.status_code == 200 and first.data["archived_at"]
    stamp = Quiz.objects.get(pk=quiz["id"]).archived_at
    assert client.post(path).status_code == 200
    assert Quiz.objects.get(pk=quiz["id"]).archived_at == stamp  # the first archive time is kept
    assert AuditLog.objects.filter(makerspace=space, action="quiz.archived").count() == 1
    assert client.delete(path).status_code == 200 and Quiz.objects.get(pk=quiz["id"]).archived_at is None
    assert AuditLog.objects.filter(makerspace=space, action="quiz.restored").count() == 1


def test_an_attempt_pending_review_can_still_be_graded_after_the_test_is_archived(world):  # noqa: F811
    space, admin, client, member, mclient = world
    quiz = create(client, space, open_points=4, show="none")
    done = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True, "o1": "Because"})
    assert done.data["status"] == "pending_review"
    assert client.post(url("admin-quiz-archive", space, quiz["id"])).status_code == 200
    pk = QuizAttempt.objects.get().pk
    graded = client.post(url("admin-quiz-attempt-grade", space, pk), {"scores": {"o1": 4}}, format="json")
    assert graded.status_code == 200 and graded.data["status"] == "passed"


def test_preview_uses_the_body_schema_and_reads_no_stored_test_and_needs_a_manager(world):  # noqa: F811
    from rest_framework.test import APIClient
    space, admin, client, member, mclient = world
    ok = client.post(url("admin-quiz-preview", space), {"schema": schema()}, format="json")
    assert ok.status_code == 200
    assert not Quiz.objects.exists()
    assert mclient.post(url("admin-quiz-preview", space), {"schema": schema()}, format="json").status_code == 403
    assert APIClient().post(url("admin-quiz-preview", space), {"schema": schema()}, format="json").status_code == 401
