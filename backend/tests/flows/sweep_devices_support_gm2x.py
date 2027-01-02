"""GAP-MACH2B: two-tenant device worlds (adapter, printer, label) for the device tenancy sweeps (decisions 1168/1172).

Every family builds a HOME and a FOREIGN tenant. ``adapter_side`` returns a tenant with one object of every kind a
signed adapter route can address (command, printer job, session, kiosk session id, watch, artifact, binding).
"""
import json
import uuid
from datetime import timedelta
from types import SimpleNamespace

from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.devices.models import AdapterBinding, MachineTypeIntegration
from apps.devices.services_adapter_kiosk import KEY as KIOSK_KEY
from apps.devices.services_adapter_sessions import REF
from apps.machines.models import MachineServiceRequest, MachineSession, ServiceQueue
from tests.devices import route_world_cx11b_g3 as rw
from tests.devices.helpers import signed_headers
from tests.flows.sweep_tenancy_support_gmach import GATES, MISSING_INT, MISSING_UUID, pair
from tests.modules.switch_matrix_object_helpers import client_for
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member

MISSING_SID = "gm2x-missing-sid"


def adapter_side(slug):
    case = adapter_case(slug, caps=rw.CAPS, extra=("locate.calibrate", "locate.indicate"))
    w = SimpleNamespace(**case)
    w.actor = case["manager"]
    w.binding = AdapterBinding.objects.get(pk=case["binding_id"])
    w.member = plain_member(f"{slug}-owner", w.space)
    w.now = timezone.now()
    AdapterBinding.objects.filter(pk=w.binding.pk).update(capabilities=sorted({*w.binding.capabilities, "artifact.upload",
                                                                        "session.stop", "checkout.kiosk"}))
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {"inventory.self_checkout", "machines.sessions"})
    w.space.save(update_fields=["enabled_features"])
    queue = ServiceQueue.objects.create(makerspace=w.space, machine_type=w.machine.machine_type, name="gm2x queue")
    w.job = MachineServiceRequest.objects.create(queue=queue, makerspace=w.space, requester=w.member, member=w.member,
        assigned_machine=w.machine, title="Retained run", status="in_progress", started_at=w.now - timedelta(minutes=5))
    session = MachineSession.objects.create(makerspace=w.space, machine=w.machine, machine_type=w.machine.machine_type,
        member=w.member, source=MachineSession.Source.DEVICE, device_job_ref=REF.format(w.device.pk),
        started_at=w.now - timedelta(minutes=3))
    sid = f"gm2x-{uuid.uuid4().hex[:27]}"  # the service reads no longer id than 32 characters
    cache.set(KIOSK_KEY.format(sid), {"device_id": str(w.device.pk), "key_version": w.device.key_version,
        "binding_id": str(w.binding.pk), "makerspace_id": w.space.pk, "user_id": w.member.pk}, 3600)
    integration = MachineTypeIntegration.objects.create(makerspace=w.space, machine_type=w.machine.machine_type,
        kind=MachineTypeIntegration.Kind.PRINTER_AGENT, enabled=False, created_by=w.actor)
    w.ids = {"command": rw.command(w).pk, "pjob": rw.printer_job(w).pk, "session": session.pk, "sid": sid,
             "watch": rw.watch(w).pk, "artifact": rw.artifact(w).pk, "binding": w.binding.pk}
    w.staff_ids = {"mtype": w.machine.machine_type_id, "integration": integration.pk, "device": w.device.pk}
    return w


MISSING = {"command": MISSING_UUID, "pjob": MISSING_UUID, "session": MISSING_INT, "sid": MISSING_SID,
           "watch": MISSING_UUID, "artifact": MISSING_UUID, "binding": MISSING_UUID}


def signed(device, private, method, target, body=None):
    """One signed request of any device kind (the adapter ``SimAdapter`` only reaches the adapter prefix)."""
    raw = b"" if body is None else json.dumps(body, separators=(",", ":")).encode()
    device.refresh_from_db()
    headers = signed_headers(device.pk, device.key_version, private, target=target, method=method, body=raw)
    return APIClient().generic(method, target, data=raw, content_type="application/json", **headers)


def refusal(response):
    return pair(response)


def refused_like_missing(foreign, gone, expect):
    """Foreign and missing answers are byte-identical and are the one expected typed refusal."""
    assert (foreign.status_code, foreign.content) == (gone.status_code, gone.content), (
        "existence oracle", pair(foreign), pair(gone), foreign.content[:200], gone.content[:200])
    assert pair(foreign) == expect, ("not the expected refusal", pair(foreign), foreign.content[:200])


def not_concealed(control, expect):
    assert pair(control) != expect and pair(control)[1] not in GATES, ("control is concealed or gated", pair(control))


__all__ = ["adapter_side", "MISSING", "signed", "refused_like_missing", "not_concealed", "client_for"]
