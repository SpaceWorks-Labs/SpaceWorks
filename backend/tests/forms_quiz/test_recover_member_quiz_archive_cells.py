"""RECOVER-MEMBER (decision 1217): roles and tenancy of the quiz archive (POST) and restore (DELETE) route.

The home manager is the control (rule 1215): the same call answers 200. A caller who may not manage quizzes gets 403 or
401 and the quiz is untouched; a foreign manager gets the identical 404 for the home quiz and for a missing id.
"""
import pytest
from rest_framework.test import APIClient

from apps.forms_quiz.models import Quiz
from tests.accounts.account_factories import make_staff
from tests.forms_quiz.test_quiz_endpoints import FEATURES, create, url, world  # noqa: F401
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]
MISSING = 2_147_000_000


def test_quiz_archive_and_restore_refuse_non_managers_and_change_nothing(world):  # noqa: F811
    space, _admin, client, _member, mclient = world
    quiz = create(client, space)
    path = url("admin-quiz-archive", space, quiz["id"])
    reader = authenticated_client(make_staff(space, username="rm-quiz-reader", role_slug="inventory_manager"))
    for api, expected in ((reader, 403), (mclient, 403), (APIClient(), 401)):
        assert api.post(path).status_code == expected
        assert api.delete(path).status_code == expected
    assert Quiz.objects.get(pk=quiz["id"]).archived_at is None
    assert client.post(path).status_code == 200  # home control: the manager is not refused
    stamp = Quiz.objects.get(pk=quiz["id"]).archived_at
    assert stamp is not None
    for api in (reader, mclient):
        assert api.delete(path).status_code == 403  # a non-manager cannot restore either
    assert Quiz.objects.get(pk=quiz["id"]).archived_at == stamp
    assert client.delete(path).status_code == 200


def test_quiz_archive_and_restore_hide_a_foreign_quiz_as_the_same_404_as_a_missing_one(world):  # noqa: F811
    space, _admin, client, _member, _mclient = world
    quiz = create(client, space)
    other = live_space("rm-quiz-foreign", MODULE_KEYS, features=FEATURES)
    foreign = authenticated_client(make_staff(other, username="rm-quiz-foreign-manager"))
    for verb in ("post", "delete"):
        theirs = getattr(foreign, verb)(url("admin-quiz-archive", space, quiz["id"]))
        missing = getattr(foreign, verb)(url("admin-quiz-archive", space, MISSING))
        assert theirs.status_code == missing.status_code == 404, verb
        assert theirs.json() == missing.json(), verb
        own_space = getattr(foreign, verb)(url("admin-quiz-archive", other, quiz["id"]))
        own_missing = getattr(foreign, verb)(url("admin-quiz-archive", other, MISSING))
        assert own_space.status_code == own_missing.status_code == 404, verb
        assert own_space.json() == own_missing.json(), verb
    assert Quiz.objects.get(pk=quiz["id"]).archived_at is None
