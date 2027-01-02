"""FLOW-MEMBER: editing a test after members have read or attempted it."""
import pytest

from apps.forms_quiz.models import QuizAttempt
from tests.forms_quiz.test_quiz_endpoints import attempt, create, schema, url, world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True)]


def _post(mclient, space, quiz_id, answers, revision):
    return mclient.post(url("member-quiz-attempts", space, quiz_id), {"answers": answers, "revision": revision},
                        format="json")


def test_submit_against_a_stale_revision_is_refused_and_uses_no_attempt(world):  # noqa: F811
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=1)
    changed = schema(max_attempts=1)
    changed["questions"][0]["quiz"]["correct"] = {"option_id": "a"}  # the key flips under the reader
    assert client.patch(url("admin-quiz", space, quiz["id"]), {"schema": changed}, format="json").status_code == 200
    stale = _post(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True}, revision=1)
    assert stale.status_code == 409 and str(stale.data["code"]) == "quiz_changed" and int(str(stale.data["current_revision"])) == 2
    assert not QuizAttempt.objects.exists()
    fresh = _post(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": True}, revision=2)
    assert fresh.status_code == 201 and fresh.data["status"] == "passed"


def test_lowering_max_attempts_below_used_closes_the_test(world):  # noqa: F811
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=3)
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": False}).status_code == 201
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": False}).status_code == 201
    assert client.patch(url("admin-quiz", space, quiz["id"]), {"schema": schema(max_attempts=1)},
                        format="json").status_code == 200
    response = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True})
    assert response.status_code == 400 and "attempts_exhausted" in str(response.content)
    history = mclient.get(url("member-quiz-attempts", space, quiz["id"]))
    assert history.data["attempts_left"] == 0 and len(history.data["results"]) == 2


def test_pending_attempt_is_graded_against_its_own_revision_after_an_edit(world):  # noqa: F811
    space, admin, client, member, mclient = world
    quiz = create(client, space, open_points=4, show="none")
    done = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True, "o1": "Because"})
    assert done.data["status"] == "pending_review"
    edited = schema(open_points=4, show="none")
    edited["questions"][2]["quiz"]["points"] = 8  # the open question is now worth more
    assert client.patch(url("admin-quiz", space, quiz["id"]), {"schema": edited}, format="json").status_code == 200
    pk = QuizAttempt.objects.get().pk
    # Revision 1 caps the open question at 4: a 5 is refused, a 4 passes.
    grade = url("admin-quiz-attempt-grade", space, pk)
    assert client.post(grade, {"scores": {"o1": 5}}, format="json").status_code == 400
    graded = client.post(grade, {"scores": {"o1": 4}}, format="json")
    assert graded.status_code == 200 and QuizAttempt.objects.get().quiz_revision == 1


def test_archived_quiz_refuses_new_attempts_but_keeps_history(world):  # noqa: F811
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=3)
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": False}).status_code == 201
    assert client.post(url("admin-quiz-archive", space, quiz["id"])).status_code == 200
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True}).status_code == 404
    assert QuizAttempt.objects.filter(quiz_id=quiz["id"]).count() == 1


def test_revert_red_without_the_revision_guard_a_stale_submit_is_graded_against_the_new_key(world, monkeypatch):  # noqa: F811
    """Revert-red (decision 1133): re-create the pre-fix behaviour (revision ignored) and show it grades wrongly."""
    from apps.forms_quiz import services_attempts, views_member
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=1)
    changed = schema(max_attempts=1)
    changed["questions"][0]["quiz"]["correct"] = {"option_id": "a"}
    assert client.patch(url("admin-quiz", space, quiz["id"]), {"schema": changed}, format="json").status_code == 200
    original = services_attempts.submit_attempt
    monkeypatch.setattr(views_member.attempts, "submit_attempt",
                        lambda user, q, answers, revision=None, *, operation_id=None:
                        original(user, q, answers, operation_id=operation_id))
    # y1 is wrong too: with the old key "b" this scores 50% (pass mark), with the flipped key it scores 0%.
    stale = _post(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": False}, revision=1)
    assert stale.status_code == 201 and stale.data["status"] == "failed"  # the bug the guard prevents
    assert QuizAttempt.objects.count() == 1


def test_editing_an_archived_quiz_bumps_the_revision_without_reopening_it(world):  # noqa: F811
    """Archived is a member-side switch only: staff may still edit; members stay locked out until restore."""
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=3)
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": False}).status_code == 201  # failed
    assert client.post(url("admin-quiz-archive", space, quiz["id"])).status_code == 200
    changed = schema(max_attempts=3)
    changed["questions"][0]["quiz"]["correct"] = {"option_id": "a"}
    edited = client.patch(url("admin-quiz", space, quiz["id"]), {"schema": changed}, format="json")
    assert edited.status_code == 200 and edited.data["revision"] == 2 and edited.data["archived_at"]
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": True}).status_code == 404
    assert QuizAttempt.objects.get().quiz_revision == 1  # the earlier attempt keeps its own revision
    assert client.delete(url("admin-quiz-archive", space, quiz["id"])).status_code == 200
    fresh = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": True})
    assert fresh.status_code == 201 and fresh.data["status"] == "passed"
