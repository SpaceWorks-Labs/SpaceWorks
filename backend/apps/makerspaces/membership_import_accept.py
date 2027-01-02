"""Accepting an imported membership (G18, #128 C-13): the only moment it links.

`claim_invitation` hands an invitation that came from an import here, inside its own
transaction and makerspace lock, AFTER it has checked that the signed-in person's
VERIFIED email equals the invitation's. Only then is the membership activated (source
`import`, no dues -- the space already counted this person as a member), the imported
term opened with the file's dates and an unknown price, and the record fields copied.
An imported term that had already ended is stored as expired history: never renewed or charged.
Someone whose membership here was ended by staff comes back only when staff decide: accepting turns the
invitation into a request, and `finish_import` runs when it is approved.
"""
from datetime import timedelta

from django.utils import timezone

from apps.audit import services as audit
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.models import ImportedMember, MakerspaceMembership, MembershipRecord, MembershipTerm


def pending_import_for(row):
    return ImportedMember.objects.select_for_update().filter(
        invitation=row, status=ImportedMember.Status.INVITED).first()


def cancel_import_for(row):
    """An invitation closed without being accepted ends its import: the next import of them invites again."""
    imported = pending_import_for(row)
    if imported is not None:
        imported.status = ImportedMember.Status.CANCELLED
        imported.save(update_fields=["status", "updated_at"])


def current_period_start(plan, space, starts_at, now):
    """An old start with no end date is in a later period by now: start that one (rolling: the current
    interval; financial year: the current year). Lifetime and fixed-end plans keep the file's start."""
    from apps.makerspaces.membership_plan_types import PlanType, interval_end, term_end
    kind = getattr(plan, "plan_type", None) or PlanType.ROLLING
    if kind == PlanType.FINANCIAL_YEAR and term_end(plan, starts_at) <= now:
        from apps.makerspaces.financial_year import fy_bounds
        return local_day_bounds(space, fy_bounds(space, now)[0])[0]
    if kind != PlanType.ROLLING:
        return starts_at
    start = to_local(space, starts_at)
    while (end := interval_end(plan, start)) <= now and end > start:
        start = end
    return start


def usable_date(day):
    """A date term arithmetic can work with: from 1900, and before the year that stands for "never ends"."""
    from apps.makerspaces.models_membership_terms import LIFETIME_ENDS_AT
    return 1900 <= day.year < LIFETIME_ENDS_AT.year


def import_term(plan, space, starts_on, ends_on, now):
    """The term accepting an import opens: (start, end or None for the plan's own end). An end already past (the
    file's, or a fixed-end plan's date) is a term to store as expired. The preview reads this too."""
    # A row stored before such a date was refused is read without it, so that person can still accept.
    starts_on = starts_on if starts_on and usable_date(starts_on) else None
    ends_on = ends_on if ends_on and usable_date(ends_on) else None
    starts_at = local_day_bounds(space, starts_on)[0] if starts_on else now
    ends_at = local_day_bounds(space, ends_on)[1] if ends_on else None
    if ends_at is None and starts_on:
        starts_at = current_period_start(plan, space, starts_at, now)
    from apps.makerspaces.membership_plan_types import term_end
    if ends_at is None and (planned_end := term_end(plan, starts_at)) <= now:
        ends_at = planned_end  # a fixed date already passed
    if ends_at is not None and ends_at <= starts_at:
        starts_at = ends_at - timedelta(days=1)
    return starts_at, ends_at


def _open_term(actor, membership, imported, space):
    from apps.makerspaces.membership_plan_services import create_term
    plan, now = imported.plan, timezone.now()
    if plan is None:
        return None
    starts_at, ends_at = import_term(plan, space, imported.starts_on, imported.ends_on, now)
    ended = ends_at is not None and ends_at <= now
    if not ended and (not plan.is_active or plan.archived_at is not None):
        return None  # a term already over is history, whatever became of its plan
    term = create_term(actor, membership, plan, starts_at=starts_at, ends_at=ends_at,
                       kind=MembershipTerm.Kind.NEW)
    # What the member paid before the import was never stored here (X6: price unknown).
    # No grace either (decision 2376): it was over before it came here, so it lapsed on its own end.
    term.grace_until = ends_at if ended else None
    MembershipTerm.objects.filter(pk=term.pk).update(price=None, grace_until=term.grace_until)
    if ended:
        # Without a term the card would say valid; an active one would be renewed and charged.
        from apps.makerspaces.membership_renewals import _expire
        _expire(term)
    return term


def accept_import(user, makerspace, row, imported):
    """Activate `imported` for `user`. Caller holds the makerspace and invitation locks."""
    from apps.makerspaces.membership_activation import _activate_membership
    from apps.makerspaces.membership_helpers import _member_role
    membership = _activate_membership(user, makerspace, user, row.assigned_role or _member_role(makerspace),
                                       request=row, source="import", skip_dues=True)
    if not isinstance(membership, MakerspaceMembership):
        from apps.makerspaces.membership_notifications import notify_membership_request_pending
        notify_membership_request_pending(membership)
        return membership
    return finish_import(user, membership, imported)


def finish_import(actor, membership, imported, *, open_term=True):
    """Give the active member what the import holds. `open_term=False`: staff chose another plan."""
    makerspace = membership.makerspace
    term = _open_term(actor, membership, imported, makerspace) if open_term else None
    if imported.state_code or imported.gstin or imported.staff_notes:
        record = MembershipRecord.objects.filter(membership=membership).first() or MembershipRecord(
            makerspace=makerspace, membership=membership)
        state_code, gstin = record.state_code or imported.state_code, record.gstin or imported.gstin
        if not (state_code and gstin and gstin[:2] != state_code):  # never join two states on one record
            record.state_code, record.gstin = state_code, gstin
        record.staff_notes = record.staff_notes or imported.staff_notes
        record.save()
    imported.status, imported.membership, imported.accepted_at = (
        ImportedMember.Status.ACCEPTED, membership, timezone.now())
    imported.save()
    audit.record(actor, "membership.import_accepted", makerspace=makerspace, target=membership,
                 meta={"membership_id": membership.pk, "imported_member_id": imported.pk,
                       "term_id": term.pk if term else None})
    return membership
