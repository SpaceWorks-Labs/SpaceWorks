"""Event admission and the charges master switch are independent of the rail."""

from decimal import Decimal

import pytest

from apps.events.models import EventRegistration
from apps.events.services_registration import register
from apps.makerspaces.guards import SurfaceOff
from apps.makerspaces.module_install import install_module
from apps.payments.models import Payment
from tests.modules.test_combo_event_money import _member, _paid_event
from tests.modules.test_offstate_money import _configured_space
from tests.modules.test_switch_matrix_objects_rest_support import switch

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("events_on", [False, True])
@pytest.mark.parametrize("tracking_on", [False, True])
@pytest.mark.parametrize("rail_on", [False, True])
def test_priced_registration_only_records_debt_with_events_and_tracking_on(events_on, tracking_on, rail_on):
    space = _configured_space("mm2-events-charges", "events", payments_on=rail_on)
    install_module(space, "membership")
    space.refresh_from_db()
    payer = _member("mm2-event-payer", space)
    event = _paid_event(space)
    if not events_on:
        switch(space, "events")
    if not tracking_on:
        # Retain the domain switch so this case isolates the master switch.
        space.enabled_features = [key for key in space.enabled_features if key != "charges.enabled"]
        space.save(update_fields=["enabled_features"])
        assert "charges.events" in space.enabled_features

    debts = Payment.objects.filter(makerspace=space)
    if not events_on:
        with pytest.raises(SurfaceOff) as refused:
            register(event, member=payer, actor=payer)
        error = refused.value
        assert (error.status_code, error.detail["code"], error.detail["module"]) == (404, "module_disabled", "events")
        assert not EventRegistration.objects.filter(event=event).exists()
        assert not debts.exists()
        return

    registration = register(event, member=payer, actor=payer)
    assert registration.status == EventRegistration.Status.REGISTERED
    assert EventRegistration.objects.filter(event=event, member=payer).get().pk == registration.pk
    if tracking_on:
        debt = debts.get()
        assert (debt.subject_type, debt.subject_id, debt.member_id, debt.amount, debt.status) == (
            Payment.SubjectType.EVENT_REGISTRATION, registration.pk, payer.pk, Decimal("12.00"), Payment.Status.PENDING,
        )
        expected_provider = Payment.Provider.STRIPE if rail_on else Payment.Provider.UNCLAIMED
        assert (debt.provider, debt.checkout_url, debt.online_rail) == (expected_provider, "", None)
    else:
        assert not debts.exists()
