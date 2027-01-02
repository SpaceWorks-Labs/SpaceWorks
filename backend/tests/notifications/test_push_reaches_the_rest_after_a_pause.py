"""A space that closes midway through a push: after it opens again the devices not reached yet still get the message,
and no device gets it twice."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import DeviceGrant
from apps.integrations.models import PushDevice
from apps.integrations.notification_delivery import send
from apps.integrations.push_interrupted import RESUME_WITHIN
from apps.notifications.models_push import MemberPushDelivery
from tests.closed_space_helpers import CLOSED, close
from tests.notifications.test_support_m1b import push_case  # noqa: F401

pytestmark = pytest.mark.django_db


def _second_device(case):
    grant = DeviceGrant.objects.get(pk=case.grant.pk)
    grant.pk, grant.attestation_subject_fingerprint = None, "e" * 64
    grant._state.adding = True
    grant.save()
    device = PushDevice(user=case.user, makerspace=case.space, device_grant=grant, provider=case.device.provider,
                        environment="development", token_fingerprint="c" * 64)
    device.set_token("m1b-second-token")
    device.save()


def _closed_before_the_second(case, monkeypatch, how):
    """The first device has its message and its answer is stored; then the space closes."""
    from apps.notifications import envelope_push_transport, member_push
    _second_device(case)
    case.prepare()
    send_child = envelope_push_transport.send_child

    def then_close(*args):
        send_child(*args)
        close(case.space, how)

    with monkeypatch.context() as patch:
        patch.setattr(envelope_push_transport, "send_child", then_close)
        with pytest.raises(member_push.REFUSED):
            send(case.parent.pk)
    assert MemberPushDelivery.objects.get().status == "sent" and len(case.calls) == 1
    type(case.space).objects.filter(pk=case.space.pk).update(archived_at=None, lifecycle_state="active")


def _expire(case, ago):
    type(case.parent).objects.filter(pk=case.parent.pk).update(claim_until=timezone.now() - ago)


def _tokens(case):
    return [call["json"]["message"]["token"] for call in case.calls]


@pytest.mark.parametrize("how", CLOSED)
def test_the_second_device_is_reached_later_and_the_first_not_again(push_case, monkeypatch, how):  # noqa: F811
    case = push_case
    _closed_before_the_second(case, monkeypatch, how)
    _expire(case, timedelta(seconds=1))
    send(case.parent.pk)
    case.parent.refresh_from_db()
    assert case.parent.state == "sent" and case.parent.claim_until is None
    assert sorted(_tokens(case)) == ["m1b-device-token", "m1b-second-token"]


def test_an_old_message_is_not_sent_any_more(push_case, monkeypatch):  # noqa: F811
    case = push_case
    _closed_before_the_second(case, monkeypatch, "suspended")
    _expire(case, RESUME_WITHIN)
    send(case.parent.pk)
    case.parent.refresh_from_db()
    assert case.parent.state == "held" and len(case.calls) == 1


@pytest.mark.parametrize("unknown", ["sending", "held"])
def test_a_device_with_an_unknown_answer_still_holds_the_whole_message(push_case, monkeypatch, unknown):  # noqa: F811
    case = push_case
    _closed_before_the_second(case, monkeypatch, "suspended")
    MemberPushDelivery.objects.update(status=unknown)
    _expire(case, timedelta(seconds=1))
    send(case.parent.pk)
    case.parent.refresh_from_db()
    assert case.parent.state == "held" and len(case.calls) == 1
