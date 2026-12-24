"""unit-scope-wider-3 S2 (decision 2296): members of every unit take the space's tests, so whole-space staff change them."""
from types import SimpleNamespace as NS

import pytest

from apps.audit.models import AuditLog
from apps.forms_quiz import services_quiz
from apps.forms_quiz.models import FormVersion, Quiz
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.fixed_roles.helpers import staff_account
from tests.forms_quiz.test_quiz_endpoints import create, schema, url, world  # noqa: F401
from tests.return_helpers import authenticated_client
from tests.unit_scope_helpers import confine, refused as refused_response, units


def test_every_quiz_write_goes_through_one_gate_that_asks_for_the_whole_space(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(services_quiz, "require_membership_feature_locked", lambda space, feature: SPACE)
    assert services_quiz._locked_space(ACTOR, SPACE) is SPACE
    limits.narrow = {services_quiz.MANAGE}
    quiz = NS(pk=1, makerspace_id=SPACE.pk)
    assert refused(services_quiz.create_quiz.__wrapped__, ACTOR, SPACE, title="T", schema={})
    assert refused(services_quiz.update_quiz.__wrapped__, ACTOR, quiz, title="T")
    assert refused(services_quiz.set_archived.__wrapped__, ACTOR, quiz, True)
    assert refused(services_quiz.set_archived.__wrapped__, ACTOR, quiz, False)


@pytest.mark.django_db(transaction=True)
def test_a_limited_lead_reads_tests_and_changes_none(world):  # noqa: F811
    space, _admin, boss, _member, _mclient = world
    quiz = create(boss, space)
    user = staff_account(space, "quiz-lead")
    confine(space, user, units(space)[0])
    lead = authenticated_client(user)
    counts = lambda: (Quiz.objects.count(), FormVersion.objects.count(),
                      AuditLog.objects.filter(action__startswith="quiz.").count())
    before = counts()
    detail, archive = url("admin-quiz-detail", space, quiz["id"]), url("admin-quiz-archive", space, quiz["id"])
    assert refused_response(lead.post(url("admin-quizzes", space), {"title": "New", "schema": schema()}, format="json"))
    assert refused_response(lead.patch(detail, {"title": "Renamed"}, format="json"))
    assert refused_response(lead.post(archive, {}, format="json"))
    assert refused_response(lead.delete(archive))
    assert counts() == before and Quiz.objects.get(pk=quiz["id"]).title == quiz["title"]
    assert lead.get(url("admin-quizzes", space)).status_code == lead.get(detail).status_code == 200
    assert boss.patch(detail, {"title": "Renamed"}, format="json").status_code == 200
