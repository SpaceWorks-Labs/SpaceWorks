"""Signed pull queue for an active integrated printer."""
from django.db.models import Q

from apps.devices.integration_access import device_binding, require_integrations
from apps.devices.models import Device
from apps.devices.printer_access import jobs_in_command_scope
from apps.devices.report_replay import binding_generation, job_generation_scopes
from apps.devices.services_locks import signed_read_admission
from apps.devices.tagout_hold import held_out
from apps.machines.models import MachineServiceRequest

QUEUE_LIMIT = 50
LIVE_STATES = ("awaiting", "reported", "needs_review")
Status = MachineServiceRequest.Status


def job_queue(principal):
    with signed_read_admission(principal, gate=require_integrations, kinds=(Device.Kind.PRINTER,)) as device:
        binding, machine, integration = device_binding(device, lock=True)
        same_type = Q(queue__machine_type_id=machine.machine_type_id) | Q(bucket__machine_id=machine.pk)
        rows = MachineServiceRequest.objects.filter(makerspace_id=device.makerspace_id).filter(
            Q(status=Status.ACCEPTED) & same_type | Q(status=Status.IN_PROGRESS, assigned_machine_id=machine.pk),
        ).order_by("accepted_at", "pk")[:QUEUE_LIMIT]
        if held_out(machine.pk):
            rows = []  # an agent that starts from this list is handed nothing for a tagged-out machine
        candidates = list(jobs_in_command_scope(device, machine).filter(
            created_at__gte=binding.created_at, state__in=LIVE_STATES, service_request_id__in=[row.pk for row in rows],
        ))
        scopes = job_generation_scopes(device, candidates)
        generation = binding_generation(binding, device.key_version)
        jobs = {job.service_request_id: job.pk for job in candidates if scopes.get(str(job.pk)) in (None, generation)}
        return {
            "machine_id": machine.pk, "machine_type_id": machine.machine_type_id,
            "integration_kind": integration.kind, "config_schema_version": integration.config_schema_version,
            "jobs": [{
                "service_request_id": row.pk, "status": row.status,
                "on_this_machine": row.assigned_machine_id == machine.pk,
                "estimated_minutes": row.estimated_minutes, "planned_grams": row.planned_grams,
                "accepted_at": row.accepted_at, "started_at": row.started_at,
                "printer_job_id": jobs.get(row.pk),
            } for row in rows],
        }
