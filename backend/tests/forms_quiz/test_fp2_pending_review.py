import pytest

from apps.audit.models import AuditLog
from tests.forms_quiz.test_quiz_endpoints import attempt, create, url, world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("limit", [1, 2, None])
def test_pending_review_refuses_a_resubmission_until_graded(world, limit):
    space, _admin, staff, _member, member = world
    quiz = create(staff, space, max_attempts=limit, open_points=4)
    quiz_id = quiz["id"]
    first = attempt(member, space, quiz_id, {"c1": {"option_id": "a"}, "y1": False, "o1": "Because"})
    assert first.status_code == 201 and first.data["status"] == "pending_review"

    blocked = attempt(member, space, quiz_id, {"o1": "Second answer"})
    assert blocked.status_code == 409
    assert blocked.data == {"code": "awaiting_review", "detail": "Your last attempt is waiting for staff to grade it."}
    history = member.get(url("member-quiz-attempts", space, quiz_id))
    assert history.status_code == 200
    assert history.data["attempts_left"] == (None if limit is None else limit - 1)
    assert [row["id"] for row in history.data["results"]] == [first.data["id"]]
    assert AuditLog.objects.filter(makerspace=space, action="quiz.attempt_submitted").count() == 1

    graded = staff.post(url("admin-quiz-attempt-grade", space, first.data["id"]), {"scores": {"o1": 0}}, format="json")
    assert graded.status_code == 200 and graded.data["status"] == "failed"
    next_attempt = attempt(member, space, quiz_id, {"o1": "Second answer"})
    if limit == 1:
        assert next_attempt.status_code == 400
        assert next_attempt.data["code"] == "attempts_exhausted"
    else:
        assert next_attempt.status_code == 201 and next_attempt.data["number"] == 2
