"""backend-B22 F1 (decision 2212): only the hosting checkout opens, only for payment-overdue read-only."""
from unittest import mock

import pytest
from django.urls import get_resolver
from django.utils import timezone

from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.space_controls.write_policy import (
    CONTROL_ROUTES, PAYMENT_ROUTES, READ_ONLY_ROUTES, SETTLEMENT_ROUTES, assert_space_writable, http_context,
)

pytestmark = [pytest.mark.area_platform]
CHECKOUT = "admin-makerspace-hosting-invoice-checkout"


def write(view_name, lifecycle, source):
    row = (lifecycle, timezone.now() if source else None, source)
    with mock.patch("apps.makerspaces.models.Makerspace.objects") as spaces:
        spaces.filter.return_value.values_list.return_value.first.return_value = row
        with http_context("/api/v1/x", view_name):
            assert_space_writable(1)


def test_a_payment_overdue_space_can_open_the_hosting_checkout():
    write(CHECKOUT, "active", "payment_overdue")


@pytest.mark.parametrize("source", ["manual", "trial_expired"])
def test_read_only_for_another_reason_gains_nothing(source):
    with pytest.raises(SpaceReadOnly):
        write(CHECKOUT, "active", source)


@pytest.mark.parametrize("source", ["", "payment_overdue"])
def test_a_paused_space_gains_nothing(source):
    with pytest.raises(SpaceSuspended):
        write(CHECKOUT, "suspended", source)


def test_every_other_named_route_stays_refused():
    names = {name for name in _names(get_resolver()) if isinstance(name, str)}
    assert PAYMENT_ROUTES == {CHECKOUT} and CHECKOUT in names
    others = names - PAYMENT_ROUTES - CONTROL_ROUTES - SETTLEMENT_ROUTES - READ_ONLY_ROUTES
    assert "admin-makerspace-hosting-invoices" in others and len(others) > 500
    allowed = []
    for name in sorted(others):
        try:
            write(name, "active", "payment_overdue")
        except SpaceReadOnly:
            continue
        allowed.append(name)
    assert allowed == []


def _names(resolver):
    for pattern in resolver.url_patterns:
        if hasattr(pattern, "url_patterns"):
            yield from _names(pattern)
        else:
            yield pattern.name


def test_the_permit_ends_with_the_request():
    write(CHECKOUT, "active", "payment_overdue")
    with pytest.raises(SpaceReadOnly):
        write("admin-inventory", "active", "payment_overdue")
