"""REVIEWFIX-630-B F3: a foreign account cannot learn that an event exists in a space with events off (625/494)."""
from uuid import uuid4

import pytest
from rest_framework.exceptions import APIException

from apps.events.hackathons.admission_transactions import command
from tests.accounts.account_factories import make_staff
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


def attempt(actor, event):
    with no_writes(), pytest.raises(APIException) as error:
        with command(event_id=event.pk, actor=actor, data={"operation_id": uuid4()}, action="test.off", owner=True):
            pytest.fail("An off command must never yield a writable context")
    return error.value.status_code, str(error.value.detail["code"])


def missing_answer(actor):
    from django.http import Http404
    with no_writes(), pytest.raises(Http404) as error:
        with command(event_id=2_000_000_000, actor=actor, data={"operation_id": uuid4()}, action="test.off", owner=True):
            pytest.fail("A missing event must never yield a writable context")
    return error.value


def test_foreign_and_account_only_answers_are_identical_to_a_missing_event_while_a_member_gets_module_disabled():
    from django.http import Http404
    from apps.accounts.models import User
    from tests.modules.switch_matrix_helpers import live_space
    space, _, _, rows = world(False)
    disable(space, "events")
    other = live_space("other-630b", {"events", "member_accounts"})
    foreign = make_staff(other, username="r630b-foreign")
    account_only = User.objects.create_user(username="r630b-account-only", password=None)
    for actor in (foreign, account_only):
        with no_writes(), pytest.raises(Http404) as error:
            with command(event_id=rows["event"].pk, actor=actor, data={"operation_id": uuid4()},
                         action="test.off", owner=True):
                pytest.fail("An off command must never yield a writable context")
        missing = missing_answer(actor)
        assert (type(error.value), str(error.value)) == (type(missing), str(missing))
    assert attempt(rows["team"].leader, rows["event"]) == (404, "module_disabled")
