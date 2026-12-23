"""Decision 223 (k), lane L3b: logging and approving volunteer hours.

Members log their own hours (pending); staff approve or reject them, or log hours for a member themselves
(staff-logged hours are approved at once: the logger is the approver, audited either way). Verified event
shift hours arrive through the events adapter (`events/volunteer_hours_adapter.py`) as PENDING entries with
their source row recorded, so one shift can never be counted twice. Approval converts approved minutes into
credits under the space's policy (`volunteer_credit.convert_available_minutes`); it never touches a price.
"""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_related_makerspaces
from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.hardware_requests.submission_idempotency import IdempotencyKeyReused
from apps.makerspaces.community_policy import CommunityError, volunteer_on
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import MakerspaceMembership, VolunteerHourEntry
from django.utils.translation import gettext


def _require_member(makerspace, member):
    if not MakerspaceMembership.objects.filter(makerspace=makerspace, user=member, status="active").exists():
        raise CommunityError("membership_required", gettext("Volunteer hours belong to an active member of this space."))


def _refuse_self_approval(actor, member_id):
    # Decision 2187: approved hours can mint a credit, so nobody (superadmins included) approves their own.
    if actor.pk == member_id:
        raise CommunityError("self_verification_forbidden",
                             gettext("Someone else must approve your volunteer hours."))


def _check(minutes, worked_on, makerspace=None):
    if not isinstance(minutes, int) or not 0 < minutes <= 1440:
        raise ValidationError({"minutes": gettext("Give between 1 and 1440 minutes.")})
    from apps.makerspaces.local_time import to_local
    today = to_local(makerspace, timezone.now()).date() if makerspace is not None else timezone.localdate()
    if worked_on > today:  # m13: the space's local day
        raise ValidationError({"worked_on": gettext("Hours cannot be logged for a future day.")})


@transaction.atomic
def log_staff_hours(actor, makerspace, member, *, key=None, **values):
    from apps.tenant_migration.gate_runtime import assert_write_allowed

    assert_write_allowed(makerspace.pk)
    makerspace = require_membership_feature_locked(makerspace, "volunteer_credit")
    _require_member(makerspace, member)
    if key is not None:
        prior = AuditLog.objects.filter(
            makerspace=makerspace, actor=actor, action="membership.volunteer_hours_logged",
            meta__idempotency_key_fingerprint=key.key,
        ).first()
        if prior is not None:
            if prior.meta["idempotency_payload_fingerprint"] != key.payload:
                raise IdempotencyKeyReused()
            return get_object_or_404(VolunteerHourEntry, pk=prior.target_id, makerspace=makerspace, member=member), True
    return log_hours(actor, makerspace, member, by_staff=True, key=key, **values), False


def log_hours(actor, makerspace, member, *, minutes, worked_on, description="", by_staff=False, key=None):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    _check(minutes, worked_on, makerspace)
    _require_member(makerspace, member)
    if by_staff:
        _refuse_self_approval(actor, member.pk)
    assert_write_allowed(makerspace.pk)
    now = timezone.now()
    with transaction.atomic():
        if not by_staff:
            makerspace = require_membership_feature_locked(makerspace, "volunteer_credit")
        entry = VolunteerHourEntry.objects.create(
            makerspace=makerspace, member=member, minutes=minutes, worked_on=worked_on,
            description=(description or "").strip()[:200], submitted_by=actor,
            status=(VolunteerHourEntry.Status.APPROVED if by_staff else VolunteerHourEntry.Status.PENDING),
            reviewed_by=actor if by_staff else None, reviewed_at=now if by_staff else None)
        meta = {"minutes": minutes, "by_staff": bool(by_staff)}
        if key is not None:
            meta.update(idempotency_key_fingerprint=key.key, idempotency_payload_fingerprint=key.payload)
        audit.record(actor, "membership.volunteer_hours_logged", makerspace=makerspace, target=entry, meta=meta)
        if by_staff:
            _convert(actor, makerspace, member)
    return entry


def review_entry(actor, entry, *, approve, note=""):
    """Staff decision on one pending entry. Only a pending entry can be decided, once."""
    with transaction.atomic():
        row = lock_related_makerspaces(
            VolunteerHourEntry.objects.select_related('makerspace')
            .filter(pk=entry.pk), role="write",
        ).select_for_update(of=('self',)).get()
        if approve:
            _refuse_self_approval(actor, row.member_id)
        if row.status != VolunteerHourEntry.Status.PENDING:
            raise CommunityError("entry_not_pending", gettext("This entry has already been decided."), 409)
        row.status = VolunteerHourEntry.Status.APPROVED if approve else VolunteerHourEntry.Status.REJECTED
        row.reviewed_by, row.reviewed_at, row.review_note = actor, timezone.now(), (note or "").strip()[:200]
        row.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
        audit.record(actor, "membership.volunteer_hours_decided", makerspace=row.makerspace, target=row,
                     meta={"approved": bool(approve), "minutes": row.minutes})
        if approve:
            _convert(actor, row.makerspace, row.member)
    return row


def _convert(actor, makerspace, member):
    if volunteer_on(makerspace):
        from apps.makerspaces.volunteer_credit import convert_available_minutes
        convert_available_minutes(actor, makerspace, member)


def approved_minutes(makerspace, member):
    from django.db.models import Sum
    return VolunteerHourEntry.objects.filter(
        makerspace=makerspace, member=member, status=VolunteerHourEntry.Status.APPROVED,
    ).aggregate(total=Sum("minutes"))["total"] or 0
