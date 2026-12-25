"""A stop also calls back the jobs that wait for the machine (screens-02b-r5 F1).

A job travels as a ``DeviceCommand``, apart from the adapter commands. Without this a job that was still waiting, or
whose lease ran out, reached the machine after "Cancel job", "Pause" or "Power off" and started it.
"""
from uuid import UUID

from apps.devices.models import DeviceCommand, PrinterJob
from apps.devices.printer_access import lock_job_parents
from apps.devices.services_commands import JOB_COMMAND_KINDS, cancel_command
from apps.devices.stop_commands import SUPERSEDED

WAITING = (DeviceCommand.Status.QUEUED, DeviceCommand.Status.LEASED)


def cancel_waiting_jobs(stop):
    """Cancel every job for the stop's machine that no bridge has confirmed; ``cancel_job`` cancels only its own job.

    The caller holds the tenant lock, which every lease and ack takes first. A confirmed job is left alone: the bridge
    stops that one. The service request stays in progress, so staff can send it again.
    """
    if stop.binding.machine_id is None or stop.capability not in ("control", "job.dispatch"):
        return
    jobs = PrinterJob.objects.filter(
        makerspace_id=stop.makerspace_id, machine_id=stop.binding.machine_id,
        command__kind__in=JOB_COMMAND_KINDS, command__status__in=WAITING)
    if stop.capability == "job.dispatch":
        jobs = jobs.filter(pk=UUID(stop.params["job_id"]))
    lock_job_parents(stop.device, jobs)
    for job_id, command_id in list(jobs.order_by("created_at", "id").values_list("pk", "command_id")):
        command = DeviceCommand.objects.select_for_update(of=("self",)).filter(pk=command_id, status__in=WAITING).first()
        if command is None:
            continue
        job = PrinterJob.objects.select_for_update(of=("self",)).get(pk=job_id)
        cancel_command(stop.binding.makerspace, job.device, command, job=job, code=SUPERSEDED, actor=stop.created_by)
