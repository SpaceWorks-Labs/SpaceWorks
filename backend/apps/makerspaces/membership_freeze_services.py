"""Start and end a membership pause (decision 980). Every change is locked, tenant-write-gated and audited.

Start: the membership must be active with a current, non-lifetime term, and may hold only one active pause.
End: the term, and every later active term of the membership, move later by the span actually paused, and that
move is written to the append-only term history as an extension. Nothing here raises a charge.
"""
from datetime import date, datetime, timedelta

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.guards import feature_off, module_off, require_module_locked
from apps.makerspaces.local_time import add_local_days, local_day_bounds, to_local
from apps.makerspaces.member_unit_scope import require_member_in_scope
from apps.makerspaces.membership_freeze import FEATURE, MAX_PAUSE_DAYS, SELF_SERVICE_FEATURE
from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from apps.makerspaces.platform import feature_enabled, module_enabled


def _require(space, key):
    if not module_enabled(space, "membership"):
        raise module_off("membership")
    if not feature_enabled(space, key):
        raise feature_off(key)


def _authorise(actor, membership, *, own_feature):
    """Staff with manage_members, or the member themself while self-service is on."""
    if rbac.can(actor, rbac.Action.MANAGE_MEMBERS, membership.makerspace_id):
        require_member_in_scope(actor, membership, rbac.Action.MANAGE_MEMBERS)
        return False
    if actor.pk == membership.user_id:
        _require(membership.makerspace, own_feature)
        return True
    raise PermissionDenied()


def _locked_membership(membership_id, space_id):
    membership = (MakerspaceMembership.objects.select_for_update(of=("self",)).select_related("user")
                  .filter(pk=membership_id, makerspace_id=space_id).first())
    if membership is None:
        raise Http404
    return membership


def start_freeze(actor, space_id, membership_id, *, resume_on, reason=""):
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = require_module_locked(space_id, "membership")
        _require(space, FEATURE)
        membership = _locked_membership(membership_id, space.pk)
        membership.makerspace = space
        by_member = _authorise(actor, membership, own_feature=SELF_SERVICE_FEATURE)
        if membership.status != "active":
            raise ValidationError({"detail": gettext("Only an active membership can be paused.")})
        now = timezone.now()
        if MembershipFreeze.objects.filter(membership=membership, status="active").exists():
            raise ValidationError({"detail": gettext("This membership is already paused.")})
        term = (membership.terms.filter(status=MembershipTerm.Status.ACTIVE, starts_at__lte=now, ends_at__gt=now)
                .order_by("-ends_at").first())
        if term is None:
            raise ValidationError({"detail": gettext("There is no current term to pause.")})
        if term.is_lifetime:
            raise ValidationError({"detail": gettext("A lifetime term never ends, so there is nothing to pause.")})
        resume_at = _resume_instant(space, resume_on, now)
        freeze = MembershipFreeze.objects.create(
            makerspace=space, membership=membership, term=term, starts_at=now, resume_at=resume_at,
            reason=(reason or "")[:200], requested_by_member=by_member, created_by=actor)
        audit.record(actor, "membership.freeze_started", makerspace=space, target=freeze, meta={
            "membership_id": membership.pk, "term_id": term.pk, "freeze_id": freeze.pk,
            "resume_at": resume_at.isoformat(), "by_member": by_member})
    return freeze


def _resume_instant(space, resume_on, now):
    if not isinstance(resume_on, date) or isinstance(resume_on, datetime):
        raise ValidationError({"resume_on": gettext("Choose the day the membership resumes.")})
    today = to_local(space, now).date()
    if resume_on <= today:
        raise ValidationError({"resume_on": gettext("The resume day must be after today.")})
    if resume_on > today + timedelta(days=MAX_PAUSE_DAYS):
        raise ValidationError({"resume_on": gettext("A pause can last at most %(days)s days.")
                               % {"days": MAX_PAUSE_DAYS}})
    return local_day_bounds(space, resume_on)[0]


def end_freeze(actor, space_id, freeze_id, *, automatic=False):
    """Resume now. Staff or the member may resume early; the sweep calls it on the resume day."""
    from apps.tenant_migration.gate_runtime import tenant_write
    with tenant_write(space_id), transaction.atomic():
        space = require_module_locked(space_id, "membership")
        freeze = MembershipFreeze.objects.select_for_update().filter(pk=freeze_id, makerspace=space).first()
        if freeze is None:
            raise Http404
        membership = _locked_membership(freeze.membership_id, space.pk)
        membership.makerspace = space
        if not automatic:
            by_member = _authorise(actor, membership, own_feature=FEATURE)
            if by_member and not freeze.requested_by_member:
                # A pause staff imposed (a dispute, damage) is theirs to lift; only the member's own pause is the member's.
                raise PermissionDenied({"detail": gettext("Staff paused this membership, so only staff can resume it."),
                                        "code": "pause_imposed_by_staff", "reason_code": "pause_imposed_by_staff"})
        if freeze.status != MembershipFreeze.Status.ACTIVE:
            raise ValidationError({"detail": gettext("This membership is not paused.")})
        now = timezone.now()
        days = max((to_local(space, now).date() - to_local(space, freeze.starts_at).date()).days, 0)
        moved, shifted = _shift_terms(actor, membership, freeze, days, now)
        freeze.status, freeze.resumed_at, freeze.resumed_by = MembershipFreeze.Status.RESUMED, now, actor
        freeze.shifted_seconds = int(shifted.total_seconds())
        freeze.save(update_fields=["status", "resumed_at", "resumed_by", "shifted_seconds"])
        audit.record(actor, "membership.freeze_ended", makerspace=space, target=freeze, meta={
            "membership_id": membership.pk, "freeze_id": freeze.pk, "shifted_seconds": freeze.shifted_seconds,
            "term_ids": moved, "automatic": automatic})
    return freeze


def _shift_terms(actor, membership, freeze, days, now):
    """Move the paused term's end (and renewal timers) and every later active term by `days` CALENDAR days.

    Whole local days (decision 627, `add_local_days`), so a term that ended at 18:00 local still ends at 18:00 after a DST
    change, instead of drifting an hour with an elapsed-seconds shift. Returns the moved term ids and the paused term's
    actual shift.
    """
    from apps.makerspaces import membership_term_history as history

    if days <= 0 or freeze.term_id is None:
        return [], timedelta(0)
    paused = MembershipTerm.objects.select_for_update(of=("self",)).filter(pk=freeze.term_id, membership=membership).first()
    if paused is None or paused.status != MembershipTerm.Status.ACTIVE:
        return [], timedelta(0)
    space = membership.makerspace

    def move(value):
        return add_local_days(space, value, days)

    later = list(MembershipTerm.objects.select_for_update(of=("self",)).filter(
        membership=membership, status=MembershipTerm.Status.ACTIVE, starts_at__gte=paused.ends_at,
    ).exclude(pk=paused.pk))
    old_end = paused.ends_at
    paused.ends_at = move(paused.ends_at)
    paused_fields = ["ends_at"]
    for field in ("grace_until", "renewal_retry_at"):
        if getattr(paused, field) is not None:
            setattr(paused, field, move(getattr(paused, field)))
            paused_fields.append(field)
    paused.save(update_fields=paused_fields)
    history.record(paused, history.TermStanding.EXTENDED, effective_at=now, actor=actor,
                   reason="Membership pause", ends_at=paused.ends_at)
    for term in later:
        term.starts_at = move(term.starts_at)
        fields = ["starts_at"]
        if not term.is_lifetime:
            term.ends_at = move(term.ends_at)
            fields.append("ends_at")
        term.save(update_fields=fields)
    return [paused.pk, *[term.pk for term in later]], paused.ends_at - old_end


def due_freezes(space_id, now):
    return MembershipFreeze.objects.filter(
        makerspace_id=space_id, status=MembershipFreeze.Status.ACTIVE, resume_at__lte=now,
    ).order_by("resume_at", "pk")

