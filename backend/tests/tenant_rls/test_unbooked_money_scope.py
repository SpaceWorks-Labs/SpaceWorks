"""Two spaces on one provider account: neither is told about the other's payments, with row security on (2473).

PostgreSQL only.
"""
import pytest
from django.db import transaction
from django.db.models import Q

from apps.audit.models import AuditLog
from apps.payments.models import MakerspacePaymentSettings, Payment
from apps.payments.unbooked_money import report_unbooked
from apps.payments.unbooked_money_facts import Money
from apps.tenant_rls.context import tenant_context


def _money(event_id, *, metadata, intent):
    return Money("stripe", "refunded", event_id, intent, 100, "inr", metadata,
                 Q(stripe_payment_intent_id=intent), False, event_id, intent)


@pytest.mark.django_db(transaction=True)
def test_the_other_spaces_payment_is_known_and_its_id_is_left_to_it(probe):
    from tests.events.test_event_organizers import make_space

    here, there = make_space("unbooked-here"), make_space("unbooked-there")
    for space in (here, there):  # one provider account
        MakerspacePaymentSettings.objects.update_or_create(
            makerspace=space, defaults={"stripe_publishable_key": "pk_one_account"})
    Payment.objects.create(
        makerspace=there, subject_type="event_registration", subject_id=1, amount="10.00", currency="inr",
        provider="stripe", stripe_payment_intent_id="pi_there")
    with tenant_context(here.pk), transaction.atomic():
        assert not Payment.objects.exists()
        # Found by its stored intent, then named by the event itself.
        report_unbooked(here, _money("evt_known", metadata={}, intent="pi_there"))
        report_unbooked(here, _money("evt_named", metadata={"makerspace_id": str(there.pk)}, intent="pi_new"))
        assert not Payment.objects.exists()  # the wider read ends with the question
    assert not AuditLog.objects.filter(action="payment.money_unbooked").exists()
