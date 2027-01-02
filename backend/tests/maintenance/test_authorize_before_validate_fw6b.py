"""FIX-W6-B: authorize BEFORE validating the body on the maintenance run and technician-consent routes (593, 733).

A plain member of the space used to get a 400 (body validation) before any permission check. Now (593/733): staff
standing without the action -> 403 `permission_denied`; a plain member or a caller from another space -> the same 404 a
missing id gets; a manager still gets the 400 for an empty body, but only after authority passed.
"""
from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.maintenance.models import MaintenanceSchedule, SubjectMaintenanceSchedule
from tests.maintenance.l16_helpers import external, world
from tests.maintenance.route_support_cx11b_g3 import foreign_client
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_isolation import cx11b_isolated_phase  # noqa: F401
from tests.return_helpers import make_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("cx11b_isolated_phase")]


def _target(w, route):
    if route == "admin-technician-consent":
        return external(w, sms_opted_in_at=timezone.now()).pk
    if route == "admin-machine-maintenance-run":
        return MaintenanceSchedule.objects.create(machine=w.machine, description="Retained", interval_days=30,
                                                  next_due=date(2099, 1, 1), created_by=w.manager).pk
    return SubjectMaintenanceSchedule.objects.create(
        makerspace=w.space, subject_type="inventory_product",
        product=w.product, description="Retained", interval_days=14,
        next_due=date(2099, 1, 1)).pk


@pytest.mark.parametrize("route", ["admin-machine-maintenance-run", "admin-subject-maintenance-run",
                                   "admin-technician-consent"])
def test_member_403_foreign_equals_missing_manager_400(route):
    w = world("fw6b-authz")
    pk = _target(w, route)
    member = make_member("fw6b-plain", w.space, membership_role="member")
    handover = make_member("fw6b-handover", w.space, membership_role="handover")
    send = lambda client, target: client.post(reverse(route, args=[target]), {}, format="json")  # noqa: E731
    refused = send(client_for(handover, w.space, False), pk)
    assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
    foreign = foreign_client(False)
    missing = send(foreign, 999999999)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")
    for outsider in (client_for(member, w.space, False), foreign):
        answer = send(outsider, pk)
        assert (answer.status_code, answer.json()) == (missing.status_code, missing.json())
    assert send(client_for(w.manager, w.space, False), pk).status_code == 400
