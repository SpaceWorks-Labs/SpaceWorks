import csv
from io import StringIO

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.forms_quiz.models import Quiz, QuizAttempt
from apps.machines.access_grants import can_use_type
from apps.machines.models import Machine
from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.forms_quiz.test_quiz_endpoints import attempt, create, url, world  # noqa: F401
from tests.machines.member_support_cx11b_g2 import member_world
from tests.return_helpers import authenticated_client


pytestmark = pytest.mark.django_db(transaction=True)


def test_quiz_search_and_csv_include_attempts_older_than_the_old_cap(world):
    space, _, client, member, _ = world
    quiz_id = create(client, space)["id"]
    membership = MakerspaceMembership.objects.get(user=member, makerspace=space)
    member.first_name = "=Oldest"
    member.save(update_fields=["first_name"])
    QuizAttempt.objects.bulk_create([
        QuizAttempt(makerspace=space, quiz_id=quiz_id, membership=membership, number=index, quiz_revision=1,
                    status="failed", result={"points": 1, "max_points": 4, "percent": 25})
        for index in range(1, 206)
    ])
    route = url("admin-quiz-attempts", space, quiz_id)
    page = client.get(route, {"page": 9, "search": "Oldest", "status": "failed"})
    assert page.status_code == 200
    assert page.data["count"] == 205 and page.data["next"] is None and page.data["previous"]
    assert [row["number"] for row in page.data["results"]] == list(range(13, 0, -1))
    bad_page = client.get(route, {"page": 10})
    assert (bad_page.status_code, bad_page.data["code"]) == (404, "not_found")
    assert client.get(route, {"search": "No Such Member"}).data["count"] == 0

    export = url("admin-quiz-attempts-export", space, quiz_id)
    response = client.get(export, {"search": "Oldest", "status": "failed"})
    assert response.status_code == 200 and response.streaming
    csv_rows = list(csv.DictReader(StringIO(b"".join(response.streaming_content).decode())))
    assert len(csv_rows) == 205 and csv_rows[-1]["attempt_number"] == "1"
    assert csv_rows[-1]["member_name"] == "'=Oldest" and "answers" not in csv_rows[-1]
    assert AuditLog.objects.get(makerspace=space, action="quiz.attempts_exported").meta["row_count"] == 205

    reader = authenticated_client(make_staff(space, username="lim-h2-quiz-reader", role_slug="inventory_manager"))
    denied = reader.get(export)
    assert (denied.status_code, denied.data["code"]) == (403, "permission_denied")


def test_pass_required_for_an_open_machine_and_type_without_another_eligible_machine():
    w = member_world(False)
    w.space.enabled_features = [*w.space.enabled_features, "membership.quizzes"]
    w.space.save(update_fields=["enabled_features"])
    staff = authenticated_client(w.staff)
    test_id = create(staff, w.space)["id"]
    foreign = Quiz.objects.create(makerspace=w.other, title="Foreign test", schema={})
    config = reverse("admin-machine-required-quiz", args=[w.machine.pk])
    wrong = staff.patch(config, {"quiz_id": foreign.pk}, format="json")
    assert (wrong.status_code, wrong.data["code"]) == (404, "not_found")
    configured = staff.patch(config, {"quiz_id": test_id}, format="json")
    assert configured.status_code == 200 and configured.data["required_quiz"] == {"id": test_id, "title": "Laser safety"}
    assert AuditLog.objects.filter(makerspace=w.space, action="machine.required_quiz_changed").count() == 1
    archive = staff.post(url("admin-quiz-archive", w.space, test_id))
    assert (archive.status_code, archive.data["code"]) == (409, "quiz_required_by_machine")

    start = reverse("member-machine-session-start", args=[w.machine.pk])
    denied = w.client.post(start, {}, format="json")
    assert (denied.status_code, denied.data["code"]) == (403, "machine_quiz_required")
    assert can_use_type(w.member, w.space, w.kind) == (False, "machine_quiz_required")
    Machine.objects.create(makerspace=w.space, machine_type=w.kind, name="Open alternative", open_to_all_members=True)
    assert can_use_type(w.member, w.space, w.kind) == (True, None)
    denied = w.client.post(start, {}, format="json")
    assert (denied.status_code, denied.data["code"]) == (403, "machine_quiz_required")

    failed = attempt(w.client, w.space, test_id, {"c1": {"option_id": "a"}, "y1": False})
    assert (failed.status_code, failed.data["status"]) == (201, "failed")
    denied = w.client.post(start, {}, format="json")
    assert (denied.status_code, denied.data["code"]) == (403, "machine_quiz_required")
    passed = attempt(w.client, w.space, test_id, {"c1": {"option_id": "b"}, "y1": True})
    assert (passed.status_code, passed.data["status"]) == (201, "passed")
    access = w.client.get(reverse("member-machine-access", args=[w.space.pk]))
    assert access.status_code == 200 and access.data["required_tests"] == [
        {"machine_id": w.machine.pk, "machine_name": w.machine.name, "quiz_title": "Laser safety",
         "quiz_id": test_id, "passed": True},
    ]
    allowed = w.client.post(start, {}, format="json")
    assert allowed.status_code == 201 and allowed.data["machine_id"] == w.machine.pk
