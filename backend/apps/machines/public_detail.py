"""Safe derived disclosures. Aggregate service estimates never carry requester data."""


from apps.makerspaces.platform import module_enabled
from .access_grants import access_needed


def training(machine):
    """Whether somebody must be given access first (decision 319: grants replaced certifications). The wire name
    `training_required` stays for older clients. None: the space does not publish it for this machine."""
    if "training" not in machine.public_fields:
        return None
    return access_needed(machine)


def queue_eligible(machine):
    return "queue_eta" in machine.public_fields and module_enabled(machine.makerspace, "machine_service")


def queue_summaries(machines):
    """One snapshot per page: per-machine final free-at summaries for opted-in machines.

    The workload includes private jobs and non-public compatible machines, but the
    summary is aggregate-only: no job, member or machine identifiers are disclosed.
    """
    from .service_queue_eta import machine_queue_summaries_for
    eligible = [machine for machine in machines if queue_eligible(machine)]
    return machine_queue_summaries_for(eligible) if eligible else {}


def queue_estimate(machine, summaries=None):
    if not queue_eligible(machine):
        return None
    if summaries is None:
        summaries = queue_summaries([machine])
    return summaries.get(machine.pk)
