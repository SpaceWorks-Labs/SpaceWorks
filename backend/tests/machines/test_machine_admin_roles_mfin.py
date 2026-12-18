"""MACH-FINISH: who may run the four /control/ machine actions. Only a superadmin; a space manager and an anonymous caller
reach no changelist action and no machine changes. The superadmin control proves the same POST really runs the action."""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.machines.models import Machine
from tests.machines.eta_helpers import world
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = pytest.mark.django_db
# action -> (fields before, fields after) for (is_active, status); the machine is put in `before` so the action has an effect
EFFECT = {"mark_idle": ((True, "maintenance"), (True, "idle")), "mark_maintenance": ((True, "idle"), (True, "maintenance")),
          "retire_selected": ((True, "idle"), (False, "offline")), "unretire_selected": ((False, "offline"), (True, "offline"))}
ACTIONS = list(EFFECT)


def _post(client, action, machine):
    return client.post(reverse("admin:machines_machine_changelist"), {"action": action, "_selected_action": [machine.pk]})


@pytest.mark.parametrize("action", ACTIONS)
def test_only_a_superadmin_runs_a_machine_action(action):
    w = world("mfin-act-" + action.replace("_", "-"), machines=1)
    machine = w.machines[0]
    before, after = EFFECT[action]
    Machine.objects.filter(pk=machine.pk).update(is_active=before[0], status=before[1])
    anon = _post(APIClient(), action, machine)
    manager = APIClient()
    manager.force_login(w.staff)
    staff = _post(manager, action, machine)
    assert (anon.status_code, staff.status_code) == EXPECT_REFUSED, (anon.status_code, staff.status_code, staff.get("Location"))
    assert Machine.objects.filter(pk=machine.pk).values_list("is_active", "status").get() == before
    if action == "retire_selected":
        return  # the allowed run of this action is proven through the model admin in test_machine_admin_actions_gm2x
    root = APIClient()
    root.force_login(superadmin("mfin-act-root-" + action))
    ran = _post(root, action, machine)
    assert ran.status_code == 302, ran.status_code
    assert Machine.objects.filter(pk=machine.pk).values_list("is_active", "status").get() == after


EXPECT_REFUSED = (302, 403)
