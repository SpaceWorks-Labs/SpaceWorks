"""Camera watch sessions (media.snapshot / media.stream): short-lived, audited and limited.

Privacy rules (FABMAN-RESEARCH 9.5): the adapter only ever sends frames while a watch session is open; a watch
lasts five minutes; each start records the viewer in an audit row. Concurrent watches and monthly snapshots are
limit keys (default none). Staff need MANAGE_DEVICES and machine scope. Job owners can watch through the member
routes. Staff can request a retention-limited recording through services_adapter_recording.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.devices.adapter_access import VIDEO_SWITCH, authorize_staff, scoped_binding
from apps.devices.models import AdapterWatch, Device
from apps.devices.report_replay import receipt_key_matches, target_audits
from apps.devices.services_adapter_commands import enqueue
from apps.devices.services_adapter_core import AdapterError
from apps.devices.services_locks import lock_tenant

WATCH_SECONDS = 300
VIDEO_CAPABILITIES = ("media.stream", "media.snapshot")


def watch_key_matches(device, watch):
    version = target_audits(device).filter(
        action="devices.adapter_watch_started", meta__watch_id=str(watch.pk),
        meta__binding_id=str(watch.binding_id),
    ).values_list("meta__key_version", flat=True).first()
    return receipt_key_matches(device, version, recorded_at=watch.created_at)


def watch_job_id(device, watch):
    return target_audits(device).filter(
        action="devices.adapter_watch_viewed", actor_id=watch.viewer_id, meta__watch_id=str(watch.pk),
    ).order_by("pk").values_list("meta__service_request_id", flat=True).first()


def require_live_viewer(actor, binding, job_id):
    """Require current access to the exact machine or job that opened this watch."""
    if (actor is None or not actor.is_active or not binding.enabled
            or (binding.target_type == "machine" and binding.machine_id is None)):
        raise NotFound()
    if job_id is None:
        try:
            authorize_staff(actor, binding.makerspace_id, binding.machine, child=VIDEO_SWITCH)
        except PermissionDenied as exc:
            raise NotFound() from exc
        return

    from apps.machines.models import MachineServiceRequest

    if not MachineServiceRequest.objects.filter(
        Q(member_id=actor.pk) | Q(member__isnull=True, requester_id=actor.pk),
        pk=job_id, makerspace_id=binding.makerspace_id, assigned_machine_id=binding.machine_id,
        status=MachineServiceRequest.Status.IN_PROGRESS,
    ).exists():
        raise NotFound()


def start_watch(actor, binding_id, reason="", record=False, *, audio=False, talk=False, notice_ack=False):
    from apps.devices.services_adapter_media import start_staff
    binding = scoped_binding(actor, binding_id, child=VIDEO_SWITCH)
    if not any(name in binding.capabilities for name in VIDEO_CAPABILITIES):
        raise AdapterError("capability_missing", "This binding has no camera capability.", status_code=409)
    return start_staff(actor, binding, reason, record, audio=audio, talk=talk, notice_ack=notice_ack)


def _owned(actor, watch_id):
    watch = AdapterWatch.objects.select_related("binding").filter(pk=watch_id).first()
    if watch is None:
        raise NotFound()
    scoped_binding(actor, watch.binding_id, child=VIDEO_SWITCH)  # tenant/scope/switch check: 404 or 403
    return watch


def request_snapshot(actor, watch_id, *, idempotency_key=None):
    """Ask the adapter for one still; allowed only while the watch is open (no watch, no frame)."""
    watch = _owned(actor, watch_id)
    with transaction.atomic():
        makerspace = lock_tenant(watch.makerspace_id)
        Device.objects.select_for_update().get(pk=watch.binding.device_id, makerspace=makerspace)
        watch = get_object_or_404(AdapterWatch.objects.select_for_update(), pk=watch.pk, makerspace=makerspace)
        if watch.status != AdapterWatch.Status.ACTIVE or watch.expires_at <= timezone.now():
            raise AdapterError("watch_ended", "This watch session has ended.", status_code=409)
        return enqueue(actor, watch.binding_id, "media.snapshot", "snapshot", {"watch_id": str(watch.pk)},
                       idempotency_key=idempotency_key, operation="adapter.snapshot")


def end_watch(actor, watch_id):
    watch = _owned(actor, watch_id)
    with transaction.atomic():
        lock_makerspaces((watch.makerspace_id,), role="write")
        ended = AdapterWatch.objects.filter(pk=watch.pk, status=AdapterWatch.Status.ACTIVE).update(
            status=AdapterWatch.Status.ENDED, ended_at=timezone.now())
        if ended:  # a repeated DELETE (retry, double click) ends nothing and must not audit a second time
            audit.record(actor, "devices.adapter_watch_ended", makerspace=watch.makerspace, target=watch.binding.device,
                         meta={"device_id": str(watch.binding.device_id), "watch_id": str(watch.pk)})
    watch.refresh_from_db()
    return watch
