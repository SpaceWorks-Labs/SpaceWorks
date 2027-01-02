"""Member push in a space that closes: nothing is claimed or sent in a closed one, and a message that left while the
space closed is not sent a second time."""
from types import SimpleNamespace

import pytest

from apps.notifications import member_push
from apps.notifications.member_push import send_envelope_push
from apps.notifications.models_push import MemberPushDelivery
from tests.closed_space_helpers import CLOSED, close
from tests.notifications.test_support_m1b import push_case  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("how", CLOSED)
def test_member_push_claims_nothing_when_the_space_closes_after_the_check(push_case, monkeypatch, how):  # noqa: F811
    case = push_case
    case.prepare()
    load = member_push.PlatformPushSettings.load
    monkeypatch.setattr(member_push, "PlatformPushSettings", SimpleNamespace(load=lambda: (close(case.space, how), load())[1]))
    result = send_envelope_push(case.parent, case.rendered)
    assert (result.accepted, result.retryable, result.error_code) == (False, True, "unavailable")
    assert not MemberPushDelivery.objects.exists() and case.calls == []


@pytest.mark.parametrize("how", CLOSED)
def test_member_push_that_left_while_the_space_closed_is_never_sent_twice(push_case, how):  # noqa: F811
    case = push_case
    case.prepare()
    case.before_http = lambda: close(case.space, how)
    send_envelope_push(case.parent, case.rendered)
    child = MemberPushDelivery.objects.get()
    assert (child.status, child.attempts, len(case.calls)) == ("sending", 1, 1)

    case.before_http = None
    type(case.space).objects.filter(pk=case.space.pk).update(archived_at=None, lifecycle_state="active")
    MemberPushDelivery.objects.update(lease_until=child.created_at)
    again = send_envelope_push(case.parent, case.rendered)
    assert (again.accepted, again.ambiguous, len(case.calls)) == (False, True, 1)
    child.refresh_from_db()
    assert (child.status, child.last_error) == ("held", "unknown_provider_outcome")
