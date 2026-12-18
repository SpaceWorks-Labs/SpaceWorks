"""JOIN-B2: staff and member test (quiz) endpoints: scoping, switches, key secrecy, versions, grading, attempts limit."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.forms_quiz.models import FormVersion, Quiz, QuizAttempt
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import LIVE_FEATURES, MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]

OPTS = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
FEATURES = sorted({*LIVE_FEATURES, "membership.quizzes"})


def schema(max_attempts=None, show="full", open_points=0):
    questions = [
        {"id": "c1", "type": "single_choice", "label": "Pick B", "required": False, "options": OPTS,
         "quiz": {"points": 2, "correct": {"option_id": "b"}, "feedback_correct": "Right",
                  "feedback_incorrect": "Secret hint"}},
        {"id": "y1", "type": "yes_no", "label": "Safe?", "required": False, "quiz": {"points": 2, "correct": True}},
    ]
    if open_points:
        questions.append({"id": "o1", "type": "long_text", "label": "Why", "required": False,
                          "quiz": {"points": open_points}})
    return {"schema_version": 2, "form_id": "safety", "revision": 1, "questions": questions,
            "quiz": {"pass_mark_percent": 50, "max_attempts": max_attempts, "show_results": show}}


def url(name, space, pk=None):
    return reverse(name, kwargs={"makerspace_id": space.pk, **({"pk": pk} if pk is not None else {})})


@pytest.fixture
def world():
    space = live_space("quiz-space", MODULE_KEYS, features=FEATURES)
    admin = make_staff(space, username="quiz-admin")
    member = make_member(space, username="quiz-member")
    return space, admin, authenticated_client(admin), member, authenticated_client(member)


def create(client, space, **kw):
    body = {"title": "Laser safety", "schema": schema(**kw)}
    response = client.post(url("admin-quizzes", space), body, format="json")
    assert response.status_code == 201, response.content
    return response.data


def attempt(mclient, space, quiz_id, answers):
    return mclient.post(url("member-quiz-attempts", space, quiz_id), {"answers": answers}, format="json")


def test_create_audited_and_versioned_and_key_hidden_from_members(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space)
    assert quiz["revision"] == 1 and quiz["schema"]["questions"][0]["quiz"]["correct"] == {"option_id": "b"}
    assert FormVersion.objects.filter(form_key=f"quiz:{quiz['id']}", revision=1).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="quiz.created").count() == 1
    read = mclient.get(url("member-quiz", space, quiz["id"]))
    assert read.status_code == 200
    body = str(read.content)
    assert "correct" not in body and "Secret hint" not in body and "feedback_" not in body
    assert read.data["schema"]["questions"][0]["quiz"] == {"points": 2}
    listed = mclient.get(url("member-quizzes", space))
    assert listed.status_code == 200 and "schema" not in listed.data["results"][0]


def test_staff_refusals_and_switches(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space)
    reader = authenticated_client(make_staff(space, username="quiz-reader", role_slug="inventory_manager"))
    assert reader.get(url("admin-quizzes", space)).status_code == 403
    assert reader.post(url("admin-quizzes", space), {"title": "x", "schema": schema()}, format="json").status_code == 403
    assert mclient.get(url("admin-quizzes", space)).status_code == 403
    other = live_space("quiz-other", MODULE_KEYS, features=FEATURES)
    outsider = authenticated_client(make_staff(other, username="quiz-outsider"))
    assert outsider.get(url("admin-quiz", space, quiz["id"])).status_code in (403, 404)
    assert outsider.get(url("admin-quiz", other, quiz["id"])).status_code == 404
    bad = client.post(url("admin-quizzes", space), {"title": "x", "schema": {"questions": []}}, format="json")
    assert bad.status_code == 400
    nokey = schema()
    del nokey["questions"][0]["quiz"]["correct"]
    assert client.post(url("admin-quizzes", space), {"title": "x", "schema": nokey}, format="json").status_code == 400
    space.enabled_features = [f for f in space.enabled_features if f != "membership.quizzes"]
    space.save()
    assert client.get(url("admin-quizzes", space)).status_code == 404
    assert mclient.get(url("member-quizzes", space)).status_code == 404


def test_edit_versions_diff_preview_and_archive(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space)
    target = url("admin-quiz", space, quiz["id"])
    same = client.patch(target, {"schema": schema()}, format="json")
    assert same.status_code == 200 and same.data["revision"] == 1
    changed = schema()
    changed["questions"][1]["label"] = "Is it safe?"
    done = client.patch(target, {"title": "Laser safety v2", "schema": changed}, format="json")
    assert done.status_code == 200 and done.data["revision"] == 2
    versions = client.get(url("admin-quiz-versions", space, quiz["id"]))
    assert [v["revision"] for v in versions.data["results"]] == [2, 1] and versions.data["current"] == 2
    diff_url = url("admin-quiz-version-diff", space, quiz["id"])
    diff = client.get(diff_url + "?from=1&to=2")
    assert diff.status_code == 200 and diff.data["changed"][0]["id"] == "y1"
    assert client.get(diff_url + "?from=1&to=9").status_code == 404
    assert client.get(diff_url + "?from=x").status_code == 400
    before = Quiz.objects.count()
    preview = client.post(url("admin-quiz-preview", space), {"schema": changed}, format="json")
    assert preview.status_code == 200 and "correct" not in str(preview.data["member_schema"])
    assert Quiz.objects.count() == before
    assert client.post(url("admin-quiz-preview", space), {"schema": {"questions": []}}, format="json").status_code == 400
    assert client.post(url("admin-quiz-archive", space, quiz["id"])).status_code == 200
    assert mclient.get(url("member-quiz", space, quiz["id"])).status_code == 404
    assert mclient.get(url("member-quizzes", space)).data["count"] == 0
    assert client.get(url("admin-quizzes", space) + "?archived=1").data["count"] == 1
    assert client.delete(url("admin-quiz-archive", space, quiz["id"])).status_code == 200
    assert mclient.get(url("member-quiz", space, quiz["id"])).status_code == 200
    assert set(AuditLog.objects.filter(makerspace=space).values_list("action", flat=True)) >= {
        "quiz.created", "quiz.updated", "quiz.archived", "quiz.restored"}


def test_attempt_grading_limit_and_member_view(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=2, show="score")
    fail = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}, "y1": False})
    assert fail.status_code == 201 and fail.data["status"] == "failed"
    assert fail.data["result"]["points"] == 0 and "questions" not in fail.data["result"]
    assert "Secret hint" not in str(fail.content)
    history = mclient.get(url("member-quiz-attempts", space, quiz["id"]))
    assert history.data["attempts_left"] == 1 and len(history.data["results"]) == 1
    ok = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True})
    assert ok.data["status"] == "passed" and ok.data["result"]["percent"] == 100.0
    assert attempt(mclient, space, quiz["id"], {}).status_code == 400  # already passed
    assert QuizAttempt.objects.get(pk=ok.data["id"]).answers != ""
    assert AuditLog.objects.filter(makerspace=space, action="quiz.attempt_submitted").count() == 2


def test_attempts_exhausted_and_unknown_answers_refused(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space, max_attempts=1)
    assert attempt(mclient, space, quiz["id"], {"zzz": 1}).status_code == 400
    assert attempt(mclient, space, quiz["id"], {"c1": {"option_id": "a"}}).status_code == 201
    response = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}})
    assert response.status_code == 400 and "attempts_exhausted" in str(response.content)


def test_outsiders_and_staff_without_membership_cannot_take_tests(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space)
    other = live_space("quiz-other2", MODULE_KEYS, features=FEATURES)
    stranger = authenticated_client(make_member(other, username="quiz-stranger"))
    assert stranger.get(url("member-quiz", space, quiz["id"])).status_code == 404
    assert attempt(stranger, space, quiz["id"], {}).status_code == 404
    assert attempt(client, space, quiz["id"], {}).status_code == 404  # a staff-only row holds no member standing
    assert not QuizAttempt.objects.exists()


def test_manual_grading_flow_and_results_summary(world):
    space, admin, client, member, mclient = world
    quiz = create(client, space, open_points=4, show="none")
    done = attempt(mclient, space, quiz["id"], {"c1": {"option_id": "b"}, "y1": True, "o1": "Because"})
    assert done.status_code == 201 and done.data["status"] == "pending_review"
    assert done.data["result"] == {"status": "pending_review", "passed": None}
    rows = client.get(url("admin-quiz-attempts", space, quiz["id"]) + "?status=pending_review").data["results"]
    assert len(rows) == 1 and rows[0]["member_name"]
    pk = rows[0]["id"]
    detail = client.get(url("admin-quiz-attempt", space, pk))
    assert detail.data["answers"] and detail.data["schema"]["questions"][0]["quiz"]["correct"]
    grade_url = url("admin-quiz-attempt-grade", space, pk)
    assert mclient.post(grade_url, {"scores": {"o1": 4}}, format="json").status_code == 403
    assert client.post(grade_url, {"scores": {"c1": 1}}, format="json").status_code == 400
    assert client.post(grade_url, {"scores": {"o1": 99}}, format="json").status_code == 400
    graded = client.post(grade_url, {"scores": {"o1": 4}}, format="json")
    assert graded.status_code == 200 and graded.data["status"] == "passed"
    assert client.post(grade_url, {"scores": {"o1": 4}}, format="json").status_code == 400
    assert AuditLog.objects.filter(makerspace=space, action="quiz.attempt_graded").count() == 1
    results = client.get(url("admin-quiz-results", space, quiz["id"])).data
    assert results["attempts"] == 1 and results["passed"] == 1 and results["average_percent"] == 100.0
    by_id = {q["id"]: q for q in results["questions"]}
    assert by_id["c1"]["correct"] == 1 and by_id["c1"]["choices"] == {"b": 1}
    assert by_id["o1"]["answered"] == 1
    other = live_space("quiz-other3", MODULE_KEYS, features=FEATURES)
    outsider = authenticated_client(make_staff(other, username="quiz-outsider3"))
    assert outsider.get(url("admin-quiz-attempt", other, pk)).status_code == 404
    assert outsider.get(url("admin-quiz-attempt", space, pk)).status_code in (403, 404)
