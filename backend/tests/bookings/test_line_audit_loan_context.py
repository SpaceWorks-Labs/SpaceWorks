from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.accounts.rbac import Action
from apps.bookings import loan_context_services
from apps.bookings.models import BookableSpace, Booking
from tests.account_split_g2_helpers import staff_for_actions
from tests.test_request_workflow import make_hardware_request, make_product, make_space


@pytest.mark.django_db
def test_booking_context_checks_resource_authority_before_locking(monkeypatch):
    tenant = make_space("booking-context-lock-scope")
    tenant.enabled_modules = list(set(tenant.enabled_modules or []) | {"bookings", "request_workflow"})
    tenant.enabled_features = list(set(tenant.enabled_features or []) | {"loans.enabled"})
    tenant.save(update_fields=["enabled_modules", "enabled_features"])
    actor, _ = staff_for_actions(tenant, "booking-context-loans-only", [Action.ACCEPT_REQUEST])
    request = make_hardware_request(tenant, make_product(tenant))
    resource = BookableSpace.objects.create(makerspace=tenant, name="Workshop")
    start = timezone.now() + timedelta(days=3)
    booking = Booking.objects.create(
        space=resource, name="Member", email="member@example.test",
        starts_at=start, ends_at=start + timedelta(hours=1),
    )
    lock = Mock()
    monkeypatch.setattr(loan_context_services, "lock_domain_parent", lock)

    with pytest.raises(NotFound) as error:
        loan_context_services.mutate(actor, request, {"booking_id": booking.pk})

    assert error.value.status_code == 404
    assert error.value.get_codes() == "not_found"
    lock.assert_not_called()
