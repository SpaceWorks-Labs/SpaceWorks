"""CX9 WP3 events cells C3/C5: the registration price seam and its connection to charges, both directions.

Decided outcomes (CLAUDE.md money rules, ``service_payments.create_for_registered_registration``):
- a debt is recorded only when the price is above zero AND ``charge_tracking_enabled`` (master ``charges.enabled``
  plus domain ``charges.events``); a free or untracked registration still succeeds and creates no Payment;
- the recorded debt and the registration survive the ``events`` module being switched off and on again unchanged.
"""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.events import services
from apps.events.models import EventRegistration
from apps.payments.models import Payment
from tests.events.collab_helpers import make_event, make_member, make_space, make_staff

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]

SUBJECT = "event_registration"


def _world(slug, features, amount):
    space = make_space(slug)
    space.enabled_features = list(features)
    space.save(update_fields=["enabled_features"])
    event = make_event(space, is_public=True)
    event.payment_amount = Decimal(amount)
    event.save(update_fields=["payment_amount"])
    member = make_member(space, "payer")
    registrar = make_staff(space, "registrar")
    return space, event, member, registrar


def _register(event, member, registrar):
    return services.register(event, member=member, actor=registrar, staff_registration=True)


@pytest.mark.parametrize("features,amount,debts", [
    (["charges.enabled", "charges.events"], "8.00", 1),
    (["charges.enabled", "charges.events"], "0.00", 0),   # free price: no debt
    ([], "8.00", 0),                                       # master off: nothing charged
    (["charges.events"], "8.00", 0),                       # domain key without the master switch
    (["charges.enabled"], "8.00", 0),                      # master without the events domain
], ids=["priced-tracked", "free", "master-off", "domain-only", "master-only"])
def test_c5_registration_debt_is_recorded_only_when_priced_and_tracked(features, amount, debts):
    space, event, member, registrar = _world("wp3-price-" + str(len(features)) + amount.replace(".", ""),
                                             features, amount)
    registration = _register(event, member, registrar)
    assert registration.status == EventRegistration.Status.REGISTERED
    rows = Payment.objects.filter(makerspace=space, subject_type=SUBJECT, subject_id=registration.pk)
    assert rows.count() == debts
    if debts:
        payment = rows.get()
        assert (payment.amount, payment.status) == (Decimal(amount), Payment.Status.PENDING)
    assert Payment.objects.filter(makerspace=space).count() == debts


def test_c3_recorded_debt_and_registration_are_retained_while_events_is_off_then_restored():
    space, event, member, registrar = _world("wp3-retain", ["charges.enabled", "charges.events"], "12.50")
    registration = _register(event, member, registrar)
    payment = Payment.objects.get(makerspace=space, subject_type=SUBJECT, subject_id=registration.pk)
    snapshot = (list(Payment.objects.order_by("pk").values()),
                list(EventRegistration.objects.order_by("pk").values()))
    audits = AuditLog.objects.count()
    original = list(space.enabled_modules)
    space.enabled_modules = [key for key in original if key != "events"]
    space.save(update_fields=["enabled_modules"])
    assert (list(Payment.objects.order_by("pk").values()),
            list(EventRegistration.objects.order_by("pk").values())) == snapshot
    space.enabled_modules = original
    space.save(update_fields=["enabled_modules"])
    assert (list(Payment.objects.order_by("pk").values()),
            list(EventRegistration.objects.order_by("pk").values())) == snapshot
    assert AuditLog.objects.count() == audits
    assert Payment.objects.get(pk=payment.pk).amount == Decimal("12.50")


def test_c3_charges_off_does_not_block_registration_and_turning_it_on_later_charges_no_one_retroactively():
    space, event, member, registrar = _world("wp3-charges-late", [], "9.00")
    first = _register(event, member, registrar)
    assert first.status == EventRegistration.Status.REGISTERED
    space.enabled_features = ["charges.enabled", "charges.events"]
    space.save(update_fields=["enabled_features"])
    assert not Payment.objects.filter(makerspace=space).exists()
    second_member = make_member(space, "second-payer")
    second = _register(event, second_member, registrar)
    assert Payment.objects.filter(makerspace=space).count() == 1
    assert Payment.objects.get(makerspace=space).subject_id == second.pk
