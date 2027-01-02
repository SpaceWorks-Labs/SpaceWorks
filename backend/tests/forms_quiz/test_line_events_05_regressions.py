"""Quiz revisions, result headers and unit scope through the normal routes."""

import pytest
from django.db import connection
from django.http import Http404
from django.test.utils import CaptureQueriesContext

from apps.constants import PRIVATE_NO_STORE
from apps.forms_quiz.models import FormVersion, QuizAttempt
from apps.forms_quiz.services_attempts import grade_attempt
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.models_member_units import MemberUnit, StaffUnitScope
from .test_quiz_endpoints import attempt, create, schema, url, world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_form_id_change_snapshots_a_new_quiz_revision(world):
    space, _, staff, _, _ = world
    quiz = create(staff, space)
    updated = {**schema(), "form_id": "safety-refresher"}
    response = staff.patch(url("admin-quiz", space, quiz["id"]), {"schema": updated}, format="json")
    assert (response.status_code, response.data["revision"], response["Cache-Control"]) == (200, 2, PRIVATE_NO_STORE)
    assert FormVersion.objects.get(makerspace=space, form_key=f"quiz:{quiz['id']}", revision=2).schema["form_id"] == (
        "safety-refresher"
    )
    response = staff.get(url("admin-quiz-version-diff", space, quiz["id"]) + "?from=1&to=2")
    assert (response.status_code, response.data["settings"]) == (
        200, [{"field": "form_id", "from": "safety", "to": "safety-refresher"}],
    )


def test_member_quiz_list_counts_only_own_attempts_in_one_query(world):
    space, _, staff, _, member = world
    first = create(staff, space, max_attempts=2)
    second = create(staff, space, max_attempts=2)
    response = attempt(member, space, first["id"], {"y1": False})
    assert (response.status_code, response["Cache-Control"]) == (201, PRIVATE_NO_STORE)

    with CaptureQueriesContext(connection) as queries:
        response = member.get(url("member-quizzes", space))
    assert response.status_code == 200
    assert {item["id"]: item["attempts_left"] for item in response.data["results"]} == {
        first["id"]: 1, second["id"]: 2,
    }
    assert not any('SELECT COUNT(*) AS "__count" FROM "forms_quiz_quizattempt"' in sql["sql"] for sql in queries)


def test_locked_grading_rechecks_member_scope(world):
    from tests.accounts.account_factories import make_staff

    space, _, staff, _, member = world
    quiz = create(staff, space, open_points=3)
    response = attempt(member, space, quiz["id"], {"o1": "My answer"})
    assert (response.status_code, response.data["status"]) == (201, "pending_review")
    pending = QuizAttempt.objects.get(pk=response.data["id"])
    space.enabled_features = sorted({*space.enabled_features, "membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_features"])
    unit = MemberUnit.objects.create(makerspace=space, name="Inside", slug="inside", code="IN", path="/IN/")
    grader = make_staff(space, username="quiz-scoped-grader")
    staff_membership = MakerspaceMembership.staff_tracks.get(makerspace=space, user=grader)
    StaffUnitScope.objects.create(makerspace=space, membership=staff_membership, unit=unit)
    # Exercise the service directly, as a member's scope may change after the view resolved the attempt.
    with pytest.raises(Http404):
        grade_attempt(grader, pending, {"o1": 1})
    pending.refresh_from_db()
    assert pending.status == "pending_review"

    response = staff.post(url("admin-quiz-attempt-grade", space, pending.pk), {"scores": {"o1": 1}}, format="json")
    assert (response.status_code, response.data["status"], response["Cache-Control"]) == (
        200, "failed", PRIVATE_NO_STORE,
    )
