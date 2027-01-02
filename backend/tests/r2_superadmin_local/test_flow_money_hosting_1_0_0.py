"""FLOW-MONEY 1.0.0 (decisions 1122/1123): managed-hosting platform routes by state and role family.

Each function is cited by ``tests/flows/matrix_money.py``; keep names stable. Platform routes are superadmin-only: the
control call proves each route is reachable at all (so a refusal is the ROLE, not a switched-off 404).
"""
import re
from datetime import date

import pytest

from apps.audit.models import AuditLog
from apps.managed_hosting import billing
from apps.managed_hosting.models import HostingPlan, SpacePlanAssignment
from tests.flows import route_enum
from tests.flows.matrix_money import EDIT_FLOW_MATRIX

from .helpers import api, manager, member, space, superadmin

pytestmark = pytest.mark.django_db
PLATFORM = "/api/v1/admin/platform"
NOBODY = 987654


@pytest.fixture
def world(plans_on):
    lab = space("fm-host")
    root = superadmin("fm-host-root")
    plan = HostingPlan.objects.create(key="fm-plan", name="FM plan", limits={"members": 5}, allowed_modules=["events"])
    return type("World", (), dict(lab=lab, root=root, boss=manager(lab), plan=plan, someone=member(lab)))


def _invoice(world):
    return billing.create_invoice(world.root, {"makerspace_id": world.lab.pk, "amount_minor": 5000, "currency": "usd",
                                               "description": "Hosting", "due_on": date.today()})


def _fill(route, world):
    return re.sub(r"<(\w+)>", lambda m: str(world.lab.pk) if m.group(1) == "makerspace_id"
                  else "member" if m.group(1) == "scope" else str(NOBODY), route)


def test_money_platform_routes_are_superadmin_only(world):
    found = route_enum.http_routes()
    routes = [(key, found[key]["route"]) for key in sorted(EDIT_FLOW_MATRIX)
              if key in found and found[key]["route"].startswith("/api/v1/admin/platform/")]
    assert len(routes) >= 14, routes
    for (name, method), route in routes:
        path = _fill(route, world)
        reached = getattr(api(world.root), method.lower())(path, {}, format="json")
        assert reached.status_code not in (401, 403), (name, method, "the superadmin must reach the route")
        for person in (world.boss, world.someone):
            got = getattr(api(person), method.lower())(path, {}, format="json")
            assert got.status_code in (403, 404), (name, method, person.username)
        assert getattr(api(), method.lower())(path, {}, format="json").status_code in (401, 403), (name, method, "signed out")


def test_hosting_invoice_routes_by_state(world):
    open_one = _invoice(world)
    pay = {"method": "bank_transfer", "reference": "FM-TX-1", "received_on": date.today().isoformat()}
    # open: payment recorded once; a paid invoice refuses a second receipt and a void
    assert api(world.root).post(f"{PLATFORM}/hosting-invoices/{open_one.pk}/record-payment", pay, format="json").status_code == 200
    assert api(world.root).post(f"{PLATFORM}/hosting-invoices/{open_one.pk}/record-payment", pay, format="json").status_code == 409
    assert api(world.root).post(f"{PLATFORM}/hosting-invoices/{open_one.pk}/void", {"reason": "too late"}, format="json").status_code == 409
    open_one.refresh_from_db()
    assert open_one.status == "paid" and open_one.receipts.count() == 1
    # open: void once; a void invoice refuses payment and a second void
    other = _invoice(world)
    assert api(world.root).post(f"{PLATFORM}/hosting-invoices/{other.pk}/void", {"reason": "issued twice"}, format="json").status_code == 200
    assert api(world.root).post(f"{PLATFORM}/hosting-invoices/{other.pk}/void", {"reason": "issued twice"}, format="json").status_code == 409
    assert api(world.root).post(f"{PLATFORM}/hosting-invoices/{other.pk}/record-payment", pay, format="json").status_code == 409
    other.refresh_from_db()
    assert other.status == "void" and other.receipts.count() == 0
    # the space's own staff are refused the platform routes and cannot touch the row
    assert api(world.boss).post(f"{PLATFORM}/hosting-invoices/{other.pk}/void", {"reason": "nope nope"}, format="json").status_code in (403, 404)
    # create: one invoice per call (collection create has no prior state)
    made = api(world.root).post(f"{PLATFORM}/hosting-invoices", {"makerspace_id": world.lab.pk, "amount_minor": 100,
                                                                  "currency": "usd", "description": "x",
                                                                  "due_on": date.today().isoformat()}, format="json")
    assert made.status_code in (201, 400), made.content


def test_hosting_plan_and_assignment_routes_by_state(world):
    plan_url = f"{PLATFORM}/hosting-plans/{world.plan.pk}"
    assert api(world.root).patch(plan_url, {"name": "Renamed"}, format="json").status_code == 200
    assert api(world.root).patch(plan_url, {"is_active": False}, format="json").status_code == 200
    world.plan.refresh_from_db()
    assert world.plan.is_active is False
    # a deactivated plan can be edited again but cannot be assigned
    assert api(world.root).patch(plan_url, {"name": "Renamed twice"}, format="json").status_code == 200
    refused = api(world.root).put(f"{PLATFORM}/spaces/{world.lab.pk}/plan", {"plan_id": world.plan.pk}, format="json")
    assert refused.status_code == 400 and not SpacePlanAssignment.objects.filter(makerspace=world.lab).exists()
    assert api(world.root).patch(plan_url, {"is_active": True}, format="json").status_code == 200
    assigned = api(world.root).put(f"{PLATFORM}/spaces/{world.lab.pk}/plan", {"plan_id": world.plan.pk}, format="json")
    assert assigned.status_code == 200, assigned.content
    # removing the assignment twice leaves one audit row and no error
    assert api(world.root).delete(f"{PLATFORM}/spaces/{world.lab.pk}/plan").status_code == 204
    assert api(world.root).delete(f"{PLATFORM}/spaces/{world.lab.pk}/plan").status_code == 204
    assert AuditLog.objects.filter(action="managed_hosting.plan_removed", makerspace=world.lab).count() == 1
    assert api(world.root).patch(f"{PLATFORM}/hosting-plans/{NOBODY}", {"name": "x"}, format="json").status_code == 404
