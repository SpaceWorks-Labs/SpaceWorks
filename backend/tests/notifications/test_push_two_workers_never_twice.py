"""Two workers on one push message: the first is slow but alive when its claim runs out, the second takes over.
Each device is claimed by one conditional update before it is called, so none is called twice."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.integrations.notification_delivery import send
from apps.notifications import envelope_push_transport
from apps.notifications.models_push import MemberPushDelivery
from tests.notifications.test_push_reaches_the_rest_after_a_pause import _expire, _second_device, _tokens
from tests.notifications.test_support_m1b import push_case  # noqa: F401

pytestmark = pytest.mark.django_db
BOTH = ["m1b-device-token", "m1b-second-token"]


def _second_worker(case):
    _expire(case, timedelta(seconds=1))
    send(case.parent.pk)


def test_taken_over_between_two_devices(push_case, monkeypatch):  # noqa: F811
    case = push_case
    _second_device(case)
    case.prepare()
    send_child, seen = envelope_push_transport.send_child, []

    def slow(*args):
        send_child(*args)
        if not seen:
            seen.append(True)
            _second_worker(case)
            assert sorted(_tokens(case)) == BOTH  # the second worker reached the other device

    monkeypatch.setattr(envelope_push_transport, "send_child", slow)
    send(case.parent.pk)  # the first worker goes on to that device and finds it taken
    assert seen and sorted(_tokens(case)) == BOTH
    case.parent.refresh_from_db()
    assert case.parent.state == "sent"


@pytest.mark.parametrize("device_claim_over", [False, True])
@pytest.mark.parametrize("call", [1, 2])
def test_taken_over_while_a_device_is_being_called(push_case, call, device_claim_over):  # noqa: F811
    case = push_case
    _second_device(case)
    case.prepare()
    started, calls_by_second = [], []

    def during_the_call():
        started.append(True)
        if len(started) != call:
            return
        if device_claim_over:
            MemberPushDelivery.objects.filter(status="sending").update(lease_until=timezone.now() - timedelta(minutes=3))
        before = len(started)
        _second_worker(case)
        calls_by_second.append(len(started) - before)

    case.before_http = during_the_call
    send(case.parent.pk)
    assert calls_by_second == [0]  # a device without an answer: the second worker holds the message and sends nothing
    assert sorted(_tokens(case)) == BOTH
    assert set(MemberPushDelivery.objects.values_list("status", flat=True)) == {"sent"}
