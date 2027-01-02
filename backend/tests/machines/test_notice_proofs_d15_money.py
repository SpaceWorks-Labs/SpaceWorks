"""D15 (decision 620): a machine-session charge reaches the member's own charge notice, once."""
from datetime import timedelta

import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.machines import sessions_service as service
from apps.machines.sessions_rules import SessionRefused
from apps.payments.models import Payment
from tests.machines.session_helpers import session_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


@pytest.fixture(autouse=True)
def inline_fanout(settings):
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False


def requester_rows(w, payment):
    return sorted(NotificationEnvelope.objects.filter(
        makerspace=w.space, event="charge_raised", audience="requester", source_kind="payments.ledger",
        source_id=str(payment.pk)).values_list("recipient_id", flat=True))


def test_machine_session_charge_raised_notifies_the_member_once_and_a_refused_confirm_adds_none():
    w = session_world("d15-session-charge")
    row = service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    service.stop(row, actor=None, reason="check_out", at=row.started_at + timedelta(minutes=45))
    assert not Payment.objects.filter(subject_type="machine_session", subject_id=row.pk).exists()
    assert NotificationEnvelope.objects.filter(makerspace=w.space, event="charge_raised").count() == 0
    service.confirm(row, w.staff)
    payment = Payment.objects.get(subject_type="machine_session", subject_id=row.pk)
    assert payment.member_id == w.member.pk and payment.status == "pending"
    assert requester_rows(w, payment) == [w.member.pk]  # "charge_raised", exactly once, to the debtor only
    before = NotificationEnvelope.objects.filter(makerspace=w.space, event="charge_raised").count()
    with pytest.raises(SessionRefused):
        service.confirm(row, w.staff)  # a second confirm is refused and raises no second charge
    assert Payment.objects.filter(subject_type="machine_session", subject_id=row.pk).count() == 1
    assert NotificationEnvelope.objects.filter(makerspace=w.space, event="charge_raised").count() == before
    assert requester_rows(w, payment) == [w.member.pk]
