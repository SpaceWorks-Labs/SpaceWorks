"""The list cap reports totals only within the scope of the visible records."""
import pytest

from apps.forms_quiz import views_member, views_results, views_staff
from apps.makerspaces.models import MakerspaceMembership, MemberUnit, MembershipUnit, StaffUnitScope
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.forms_quiz.test_quiz_endpoints import FEATURES, attempt, create, schema, url, world  # noqa: F401
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db(transaction=True)


def test_staff_and_member_quiz_lists_count_before_the_cap(world, monkeypatch):
    space, _, staff, _, member = world
    monkeypatch.setattr(views_staff, "LIST_CAP", 1)
    monkeypatch.setattr(views_member, "LIST_CAP", 1)
    first = create(staff, space)
    second = create(staff, space)
    other = live_space("quiz-cap-other", MODULE_KEYS, features=FEATURES)
    create(authenticated_client(make_staff(other, username="other-author")), other)

    for client, route in [(staff, "admin-quizzes"), (member, "member-quizzes")]:
        response = client.get(url(route, space))
        assert response.status_code == 200
        assert response.data["count"] == 2
        # Decision 2094: the standard envelope; `truncated` is gone and `next` pages on.
        assert "truncated" not in response.data and response.data["next"] and response.data["previous"] is None
        assert [row["id"] for row in response.data["results"]] == [first["id"]]
        assert "schema" not in response.data["results"][0]
        page_two = client.get(url(route, space) + "?page=2")
        assert page_two.status_code == 200 and page_two.data["next"] is None and page_two.data["previous"]
        assert [row["id"] for row in page_two.data["results"]] == [second["id"]]

    response = staff.post(url("admin-quiz-archive", space, second["id"]))
    assert response.status_code == 200
    response = staff.get(url("admin-quizzes", space) + "?archived=1")
    assert response.status_code == 200
    assert response.data["count"] == 1
    assert response.data["next"] is None
    assert [row["id"] for row in response.data["results"]] == [second["id"]]


def test_staff_attempt_count_respects_the_status_filter_and_permissions(world, monkeypatch):
    space, _, staff, _, member = world
    quiz_id = create(staff, space)["id"]
    monkeypatch.setattr(views_results, "LIST_CAP", 1)
    missed = {"c1": {"option_id": "a"}, "y1": False}
    assert attempt(member, space, quiz_id, missed).status_code == 201
    latest_miss = attempt(member, space, quiz_id, missed)
    assert latest_miss.status_code == 201
    assert attempt(member, space, quiz_id, {"c1": {"option_id": "b"}, "y1": True}).status_code == 201

    route = url("admin-quiz-attempts", space, quiz_id) + "?status=failed"
    response = staff.get(route)
    assert response.status_code == 200
    assert response.data["count"] == 2
    assert "truncated" not in response.data and response.data["next"]
    assert [row["id"] for row in response.data["results"]] == [latest_miss.data["id"]]

    reader = authenticated_client(make_staff(space, username="quiz-cap-reader", role_slug="inventory_manager"))
    denied = reader.get(route)
    assert (denied.status_code, denied.data["code"]) == (403, "permission_denied")

    other = live_space("quiz-attempt-other", MODULE_KEYS, features=FEATURES)
    outsider = authenticated_client(make_staff(other, username="quiz-cap-outsider"))
    hidden = outsider.get(url("admin-quiz-attempts", other, quiz_id))
    assert (hidden.status_code, hidden.data["code"]) == (404, "not_found")


def test_member_history_uses_own_attempts_and_the_label_from_that_revision(world):
    space, _, staff, _, member = world
    quiz_id = create(staff, space, max_attempts=3)["id"]
    wrong = {"c1": {"option_id": "a"}, "y1": False}
    mine = attempt(member, space, quiz_id, wrong)
    assert mine.status_code == 201
    other = authenticated_client(make_member(space, username="quiz-history-other"))
    assert attempt(other, space, quiz_id, wrong).status_code == 201

    results = staff.get(url("admin-quiz-results", space, quiz_id))
    assert results.status_code == 200
    choice = next(question for question in results.data["questions"] if question["id"] == "c1")
    assert choice["option_labels"] == {"a": "A", "b": "B"}
    assert choice["choices"] == {"a": 2}

    revised = schema(max_attempts=3)
    revised["questions"][0]["label"] = "Choose the safe option"
    response = staff.patch(url("admin-quiz", space, quiz_id), {"schema": revised}, format="json")
    assert response.status_code == 200
    assert response.data["revision"] == 2

    history = member.get(url("member-quiz-attempts", space, quiz_id))
    assert history.status_code == 200
    assert history.data["attempts_left"] == 2
    assert [row["id"] for row in history.data["results"]] == [mine.data["id"]]
    assert {row["id"]: row["label"] for row in history.data["results"][0]["result"]["questions"]} == {
        "c1": "Pick B", "y1": "Safe?",
    }


def test_unit_scoped_staff_counts_exclude_members_outside_their_unit(world):
    space, _, staff, member, member_client = world
    space.enabled_features = sorted({*space.enabled_features, "membership.units", "membership.unit_scoped_staff"})
    space.save(update_fields=["enabled_features"])
    unit = MemberUnit.objects.create(makerspace=space, name="Inside", slug="inside", code="IN", path="/IN/")
    enrolled = MakerspaceMembership.objects.get(makerspace=space, user=member)
    MembershipUnit.objects.create(makerspace=space, membership=enrolled, unit=unit)
    scoped = make_staff(space, username="quiz-unit-reader")
    scoped_membership = MakerspaceMembership.staff_tracks.get(makerspace=space, user=scoped)
    StaffUnitScope.objects.create(makerspace=space, membership=scoped_membership, unit=unit)
    scoped_client = authenticated_client(scoped)

    quiz_id = create(staff, space)["id"]
    missed = {"c1": {"option_id": "a"}, "y1": False}
    visible = attempt(member_client, space, quiz_id, missed)
    assert visible.status_code == 201
    other = authenticated_client(make_member(space, username="quiz-other-unit"))
    hidden = attempt(other, space, quiz_id, missed)
    assert hidden.status_code == 201

    quizzes = scoped_client.get(url("admin-quizzes", space))
    assert quizzes.status_code == 200
    assert quizzes.data["results"][0]["attempts"] == 1
    attempts = scoped_client.get(url("admin-quiz-attempts", space, quiz_id))
    assert attempts.status_code == 200
    assert attempts.data["count"] == 1
    assert attempts.data["next"] is None
    assert [row["id"] for row in attempts.data["results"]] == [visible.data["id"]]
    refused = scoped_client.get(url("admin-quiz-attempt", space, hidden.data["id"]))
    assert (refused.status_code, refused.data["code"]) == (404, "not_found")
