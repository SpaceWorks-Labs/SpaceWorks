"""DEEP-UX-6: loans due back appear on the staff Schedule, only for people who run lending in that space."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.hardware_requests.models import HardwareRequest
from apps.operations.schedule_loans import build_schedule_with_loans, loans_available
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_accepted_request, make_product, make_space

pytestmark = pytest.mark.django_db

MODULES = ("machines", "events", "bookings", "request_workflow", "staff_admin")


def _space(slug):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | set(MODULES))
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    return space


def _loan(space, name, due_in):
    loan = make_accepted_request(space, make_product(space, name=name), 1)
    HardwareRequest.objects.filter(pk=loan.pk).update(status="issued", return_due_at=timezone.now() + due_in)
    return loan


def _loans(payload):
    return [row for row in payload["entries"] if row["layer"] == "loans"]


def test_space_and_inventory_managers_see_loans_due_back_with_a_ledger_link():
    space = _space("dux6-loans")
    due = _loan(space, "Oscilloscope", timedelta(days=2))
    late = _loan(space, "Soldering station", timedelta(hours=-3))
    for slug in ("space_manager", "inventory_manager"):
        person = staff_account(space, f"dux6-{slug}", slug)
        payload = build_schedule_with_loans(person, space, start=(timezone.now() - timedelta(days=1)).date().isoformat())
        rows = {row["id"]: row for row in _loans(payload)}
        assert "loans" in payload["layers"]
        assert set(rows) == {due.pk, late.pk}
        assert rows[due.pk]["title"] == "Due back: Oscilloscope" and rows[due.pk]["status"] == "due"
        assert rows[late.pk]["status"] == "overdue"
        assert rows[due.pk]["area"] == "lending"
        assert rows[due.pk]["link"] == {"tab": "ledger", "filters": {"q": "Oscilloscope"}}
        assert {"area": "lending", "count": 2} in payload["groups"]


def test_roles_without_lending_actions_get_no_loans_layer():
    space = _space("dux6-noloans")
    _loan(space, "Multimeter", timedelta(days=1))
    for slug in ("machine_manager", "event_manager", "booking_manager"):
        person = staff_account(space, f"dux6-no-{slug}", slug)
        payload = build_schedule_with_loans(person, space)
        assert "loans" not in payload["layers"] and not _loans(payload)


def test_lending_switched_off_hides_the_layer_even_for_the_space_manager():
    space = _space("dux6-loansoff")
    _loan(space, "Drill", timedelta(days=1))
    sm = staff_account(space, "dux6-off-sm", "space_manager")
    assert loans_available(sm, space)
    space.enabled_features = [key for key in space.enabled_features if key != "loans.enabled"]
    space.save(update_fields=["enabled_features"])
    assert not loans_available(sm, space)
    assert "loans" not in build_schedule_with_loans(sm, space)["layers"]


def test_another_spaces_loans_never_appear_and_the_route_refuses_a_foreign_space():
    home, other = _space("dux6-home"), _space("dux6-other")
    _loan(other, "Foreign scope", timedelta(days=1))
    sm = staff_account(home, "dux6-home-sm", "space_manager")
    assert not _loans(build_schedule_with_loans(sm, home))
    client = authenticated_client(sm)
    assert client.get(reverse("operations-schedule", args=[other.pk])).status_code == 404


def test_layer_filter_over_the_route_keeps_or_drops_loans():
    space = _space("dux6-filter")
    _loan(space, "Laser cutter key", timedelta(days=1))
    client = authenticated_client(staff_account(space, "dux6-filter-sm", "space_manager"))
    url = reverse("operations-schedule", args=[space.pk])
    only = client.get(url + "?layers=loans").json()
    assert only["entries"] and {row["layer"] for row in only["entries"]} == {"loans"}
    assert "loans" in only["layers"]
    without = client.get(url + "?layers=events").json()
    assert not _loans(without) and "loans" in without["layers"]
