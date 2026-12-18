"""Kernel-only public printer-service contract."""

from django.utils.translation import gettext
from decimal import Decimal
import json

from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import NotFound, ValidationError
from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac

from apps.machines.metering import ConsumablePoolUnit
from apps.machines.models import (
    MachineConsumablePool,
    MachineServiceRequest,
    ServiceQueue,
    ServiceRequestFile,
)
from apps.machines.print_uploads import validate_print_upload

from apps.machines.printer_capabilities import resolve_global_printer_type
from apps.machines.service_public_queue import PUBLIC_QUEUE_NAME
from apps.machines.service_queue_eta import queue_snapshot_for
from apps.machines.service_storage import create_staged_queue_file, finalize_file
from apps.machines.service_workflow import submit
from apps.makerspaces import limits
from apps.makerspaces.servability import servable_queryset


def _kernel_queues(makerspace):
    printer_type = resolve_global_printer_type()
    if printer_type is None:
        return ServiceQueue.objects.none()
    return rbac.scope_verified_tenant(ServiceQueue.objects.all(), makerspace).filter(
        is_active=True,
        machine_type=printer_type,
    )


def public_queues(makerspace):
    return _kernel_queues(makerspace).order_by("name", "id")


def _eligible_public_pools(makerspace):
    printer_type = resolve_global_printer_type()
    if printer_type is None:
        return MachineConsumablePool.objects.none()
    serves_printers = (
        Q(machine_type=printer_type)
        | Q(machine__machine_type=printer_type)
        | Q(machine__isnull=True, machine_type__isnull=True)
    )
    return rbac.scope_verified_tenant(MachineConsumablePool.objects.all(), makerspace).filter(
        serves_printers,
        is_active=True,
        is_public=True,
        remaining_grams__gt=0,
        unit=ConsumablePoolUnit.GRAMS,
    )


def public_pools(makerspace):
    return _eligible_public_pools(makerspace).order_by("material", "color", "id")


def resolve_queue(makerspace, queue_id, *, compatibility=False):
    """Resolve an active public queue; canonical requests never create a queue."""
    rows = _kernel_queues(makerspace)
    if compatibility:
        row = rows.filter(legacy_print_bucket_id=queue_id).first() if queue_id is not None else rows.filter(name=PUBLIC_QUEUE_NAME).first()
    elif queue_id is not None:
        row = rows.filter(pk=queue_id).first()
    else:
        choices = list(rows[:2])
        row = choices[0] if len(choices) == 1 else None
    if row is None:
        raise ValidationError({"queue_id": gettext("Select an active public printer queue.")})
    return row


@transaction.atomic
def stage_upload(makerspace, data, actor, *, compatibility=False, legacy_presigner=None):
    makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
    queue = resolve_queue(makerspace, data.get("queue_id"), compatibility=compatibility)
    from apps.machines.job_intake import require_member_job_gate
    require_member_job_gate(makerspace, actor, queue.machine_type)
    try:
        content_type = validate_print_upload(data["kind"], data["filename"], data.get("content_type", ""))
    except ValueError as exc:
        raise ValidationError({"file": str(exc)}) from exc
    upload, presigned = create_staged_queue_file(
        queue, actor=actor, filename=data["filename"], content_type=content_type,
        kind="model" if data["kind"] == "stl" else "screenshot", **({"size": data.get("size")} if data.get("size") is not None else {}),
    )
    return {"file_id": upload.id, "upload": presigned}

def _settings(value):
    if value in (None, ""):
        return None
    if isinstance(value, dict):
        return value
    try:
        value = json.loads(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"preferred_settings": gettext("Printer preferred settings must be an object.")}) from exc
    if not isinstance(value, dict):
        raise ValidationError({"preferred_settings": gettext("Printer preferred settings must be an object.")})
    return value


def _kernel_payload(queue, data):
    pool = None
    if data.get("consumable_pool_id") is not None:
        pool = _eligible_public_pools(queue.makerspace).filter(
            pk=data["consumable_pool_id"]
        ).first()
        if pool is None:
            raise ValidationError({"consumable_pool_id": gettext("Invalid or inactive consumable pool.")})
    from .material_catalogue import config_for, catalogue
    config = config_for(queue.makerspace, queue.machine_type)
    if not config["accepted_materials"] or not config["accepted_colours"]:
        raise ValidationError({"material": gettext("This makerspace has no accepted materials.")})
    material, color = data.get("material", ""), data.get("color", "")
    if pool:
        material, color = material or pool.material, color or pool.color
    no_preference = pool is None and not material and not color
    material = material or config["accepted_materials"][0]
    if not color:
        colours = next((row["colours"] for row in catalogue(queue.makerspace, queue.machine_type)
                        if row["name"].casefold() == material.casefold()), [])
        if not colours:
            raise ValidationError({"material": gettext("Select an accepted material with available colours.")})
        color = colours[0]
    payload = {"requested_material": material, "requested_color": color, "quantity": data.get("quantity", 1), "project_brief": data.get("project_brief", "")}
    if no_preference:
        payload["no_filament_preference"] = True
    if data.get("estimated_filament_grams") not in (None, Decimal("0"), 0):
        payload["estimated_grams"] = str(data["estimated_filament_grams"])
    if pool:
        payload["requested_consumable_pool"] = pool.pk
    if (settings := _settings(data.get("preferred_settings"))) is not None:
        payload["preferred_settings"] = settings
    return payload


def submit_request(makerspace, data, actor, *, compatibility=False, submission_key=None):
    """Submit a kernel request and charge print quota exactly once."""
    # The 3D-printer form is an alias of the uniform job intake (#140): same gate and limit.
    from apps.machines import job_intake
    with transaction.atomic():
        makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
        if (prior := job_intake.replay_submission(makerspace, actor, submission_key)) is not None:
            return prior
        queue = resolve_queue(makerspace, data.get("queue_id"), compatibility=compatibility)
        job_intake.require_member_job_gate(makerspace, actor, queue.machine_type)
        from apps.machines.job_rules import require_open_job_limit
        require_open_job_limit(makerspace, actor, queue.machine_type)
        limits.check_quota(makerspace, "print", adding=1)
        row = submit(queue, actor, member=actor, actor=actor, requester_name=actor.display_name or "", contact_email=actor.email or "", contact_phone=actor.phone or "", title=data["title"], description=data.get("description", ""), source_link=data.get("source_link", ""), capability_payload=_kernel_payload(queue, data), certification_override_reason=data.get("certification_override_reason", ""))
        ids = data.get("file_ids") or []
        files = list(ServiceRequestFile.objects.select_for_update().filter(id__in=ids, makerspace=makerspace, queue=queue, owner_user_id=actor.pk, service_request__isnull=True, attached_at__isnull=True))
        if len(files) != len(set(ids)):
            raise ValidationError({"file_ids": gettext("One or more uploads are invalid, already used, or not yours.")})
        for file in files:
            finalize_file(row, file_id=file.pk, actor=actor)
        job_intake.record_submission(row, submission_key)
        return row


class _StatusProjection:
    """PII-free facts only; ``_row`` lets the shared snapshot read the raw status."""

    def __init__(self, row, *, printer=True):
        self._row = row
        self.id = row.pk
        self.public_token = row.public_token
        printing = printer and row.status == MachineServiceRequest.Status.IN_PROGRESS
        self.status = "printing" if printing else row.status
        self.title, self.created_at = row.title, row.created_at
        self.accepted_at, self.started_at, self.completed_at = row.accepted_at, row.started_at, row.completed_at
        self.cancelled_at = row.cancelled_at
        self.estimated_minutes = row.estimated_minutes


def status_context(rows):
    """One request-scoped snapshot for ETA plus the legacy count fields (they agree)."""
    snapshot = queue_snapshot_for(rows)
    counts = {row.pk: snapshot.counts(row) for row in rows}
    return {"queue_snapshot": snapshot, "queue_counts": {pk: value for pk, value in counts.items() if value}}


def public_status(public_token):
    """Return a PII-free printer-status projection or 404."""
    printer_type = resolve_global_printer_type()
    if printer_type is None:
        raise NotFound()
    # Identity comes from the resolved global printer type rather than a slug, and
    # tenancy stays routed through the servability policy rather than a raw
    # archived_at filter.
    kernel = servable_queryset(MachineServiceRequest.objects.select_related("makerspace").filter(
        public_token=public_token,
        queue__machine_type=printer_type,
    ), relation="makerspace").first()
    if kernel is None:
        raise NotFound()
    # The token names a job in ONE makerspace, so the module and edition gates are that
    # space's: a space that switched off `machine_service` (which the retired `printing`
    # module folded into, 340b) stops publishing job status, exactly like every other
    # printer surface (module off and edition-hidden both answer 404).
    from apps.makerspaces.editions import require_public_surface
    from apps.makerspaces.platform import module_enabled

    require_public_surface("machine_service")
    if not module_enabled(kernel.makerspace, "machine_service"):
        from apps.makerspaces.guards import module_off
        raise module_off("machine_service")
    return _StatusProjection(kernel), status_context([kernel])
