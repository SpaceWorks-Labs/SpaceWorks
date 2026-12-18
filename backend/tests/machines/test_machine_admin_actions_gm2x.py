"""GAP-MACH2B (decisions 1150/1172): the four /control/ machine actions on allowed and refused rows.

Each action is run by a superadmin on a mixed queryset through the model admin (as the changelist does). A refused row
never aborts the others: it adds one ERROR message and leaves the machine unchanged, an allowed row changes and audits.
"""
import pytest
from django.contrib import admin
from django.test import RequestFactory

from apps.audit.models import AuditLog
from apps.machines.admin import MachineAdmin
from apps.machines.models import Machine
from tests.machines.eta_helpers import job, world
from tests.r2_superadmin_local.helpers import superadmin

pytestmark = pytest.mark.django_db


def _run(action, rows, monkeypatch):
    model_admin = MachineAdmin(Machine, admin.site)
    sent = []
    monkeypatch.setattr(model_admin, "message_user", lambda request, message, level=None: sent.append((level, str(message))))
    request = RequestFactory().post("/")
    request.user = superadmin("gm2x-root")
    getattr(model_admin, action)(request, Machine.objects.filter(pk__in=[m.pk for m in rows]).order_by("pk"))
    return sent


def _retire(machine):
    Machine.objects.filter(pk=machine.pk).update(is_active=False, status="offline")


def test_retire_selected_retires_an_idle_machine_and_refuses_one_with_live_work(monkeypatch):
    w = world("gm2x-adm-retire", machines=2)
    idle, busy = w.machines
    row = job(w, "Accepted run")
    row.status, row.assigned_machine = "accepted", busy  # an accepted job on the machine is live work (decision 1124)
    row.save(update_fields=["status", "assigned_machine"])
    sent = _run("retire_selected", [idle, busy], monkeypatch)
    assert [level for level, _ in sent] == ["ERROR", None]
    assert sent[0][1].startswith(f"{busy}: ") and sent[1][1] == "Retired 1 machine(s)."
    assert [Machine.objects.get(pk=m.pk).is_active for m in (idle, busy)] == [False, True]
    assert AuditLog.objects.filter(action="machine.retired", makerspace=w.space).count() == 1


def test_unretire_selected_reactivates_a_retired_machine_and_refuses_one_whose_module_is_off(monkeypatch):
    live, dark = world("gm2x-adm-unretire", machines=1), world("gm2x-adm-dark", machines=1)
    _retire(live.machines[0])
    _retire(dark.machines[0])
    dark.space.enabled_modules = sorted(set(dark.space.enabled_modules) - {"machines"})
    dark.space.save(update_fields=["enabled_modules"])
    sent = _run("unretire_selected", [live.machines[0], dark.machines[0]], monkeypatch)
    assert [level for level, _ in sent] == ["ERROR", None]
    assert sent[0][1].startswith(f"{dark.machines[0]}: ") and sent[1][1] == "Reactivated 1 machine(s)."
    assert [Machine.objects.get(pk=w.machines[0].pk).is_active for w in (live, dark)] == [True, False]
    assert AuditLog.objects.filter(action="machine.unretired").count() == 1


@pytest.mark.parametrize("action,target,label", [("mark_maintenance", "maintenance", "Set maintenance on"),
                                                 ("mark_idle", "idle", "Set idle on")])
def test_status_actions_change_an_active_machine_and_refuse_a_retired_one(action, target, label, monkeypatch):
    w = world(f"gm2x-adm-{target}", machines=2)
    active, retired = w.machines
    if target == "idle":
        Machine.objects.filter(pk=active.pk).update(status="maintenance")
    _retire(retired)
    sent = _run(action, [active, retired], monkeypatch)
    assert [level for level, _ in sent] == ["ERROR", None]
    assert sent[0][1].startswith(f"{retired}: ") and sent[1][1] == f"{label} 1 machine(s)."
    assert Machine.objects.get(pk=active.pk).status == target
    assert Machine.objects.get(pk=retired.pk).status == "offline"
