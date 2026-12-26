"""Per-space erasure requests (X29): a member asks ONE space to anonymise their data.

Behind `membership.erasure`. The member asks (or staff record a request made by e-mail) (with an optional note) and may withdraw an
open request; staff with `manage_members` approve or reject with a note. The decision is
sent to the member.

Approval anonymises what THIS space holds about the membership and ends it:
* the membership is ended as a voluntary departure (`membership.left`), which also ends
  its terms (paid ones open a refund due under the policy, #68), its card and sessions;
* the record (state code, GSTIN, staff notes), titles, member profile, application
  answers, durable member answers and any imported-row details are blanked or removed;
* their gift pledges here are cancelled, so no new charge is raised;
* money rows (payments, refunds, settlements) and the audit log are KEPT, and the
  account itself is never deleted (account deletion belongs to U-C). Only a walk-in, a contact without a
  sign-in, goes with the daily purge once no space knows them any more (decision 2387).

Approval waits until nothing is open here: no tools out, no money owed, no open work. It is the
rule of account deletion (`accounts/account_deletion_blockers.py`) limited to this space (2263b).
"""
from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.makerspaces.member_unit_scope import require_member_in_scope, require_user_in_scope
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import MakerspaceMembership, MembershipErasureRequest

REASON = "Erasure request approved"
IMPORTED_BLANKS = dict.fromkeys(("name", "email", "phone", "state_code", "gstin", "staff_notes", "external_number"), "")


class ErasureBlocked(APIException):
    """409 `erasure_blocked`: `blockers` lists what the member still has open at this space."""

    status_code = 409

    def __init__(self, blockers):
        super().__init__()
        self.error_code = "erasure_blocked"
        self.detail = {"code": self.error_code, "blockers": blockers, "detail": gettext(
            "This person still has open business here. Finish it before you erase their records.")}


def blockers_for(rows, makerspace_id):
    """`{user id: [{code, count}]}` for the undecided requests among `rows`."""
    from apps.accounts.account_deletion_blockers import obligations_in_space
    return obligations_in_space([row.person for row in rows if row.status == row.Status.REQUESTED], makerspace_id)


def _lock(makerspace_id):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    assert_write_allowed(makerspace_id)
    return require_membership_feature_locked(makerspace_id, "erasure")


def request_erasure(member, membership, note=""):
    try:
        with transaction.atomic():
            space = _lock(membership.makerspace_id)
            membership = MakerspaceMembership.objects.select_for_update().get(pk=membership.pk)
            if membership.user_id != member.pk:
                raise NotFound(gettext("Membership not found."))
            row = MembershipErasureRequest.objects.create(
                makerspace=space, membership=membership, member_note=(note or "").strip()[:1000])
            audit.record(member, "membership.erasure_requested", makerspace=space, target=row,
                         meta={"membership_id": membership.pk, "request_id": row.pk})
    except IntegrityError as exc:
        raise ValidationError({"detail": gettext("An erasure request is already open.")}) from exc
    return row


def record_erasure(actor, membership, reason):
    """Staff enter a request the person made outside the product (decision 2125). The decision flow is unchanged.

    The person is told at once, so they can withdraw a request they never made (decision 2364).
    """
    try:
        with transaction.atomic():
            space = _lock(membership.makerspace_id)
            membership = MakerspaceMembership.objects.select_for_update().get(pk=membership.pk)
            row = MembershipErasureRequest.objects.create(
                makerspace=space, membership=membership, member_note=reason)
            audit.record(actor, "membership.erasure_recorded", makerspace=space, target=row,
                         meta={"membership_id": membership.pk, "request_id": row.pk, "reason": reason})
            person = membership.user
            # A walk-in has no sign-in to read it with, and a limited account gets no messages: the queue then says "not told".
            if not person.is_walk_in and person.is_active and person.access_status == person.AccessStatus.ACTIVE:
                from apps.makerspaces.notifications_l4 import notify_erasure_recorded
                notify_erasure_recorded(row)
    except IntegrityError as exc:
        raise ValidationError({"detail": gettext("An erasure request is already open.")}) from exc
    return row


def withdraw(member, row):
    with transaction.atomic():
        space = _lock(row.makerspace_id)
        # of=("self",): the membership link is nullable (guest requests), and PostgreSQL will not lock that side.
        row = MembershipErasureRequest.objects.select_for_update(of=("self",)).select_related("membership").get(pk=row.pk)
        if row.person.pk != member.pk or row.status != row.Status.REQUESTED:
            raise ValidationError({"detail": gettext("This request can no longer be withdrawn.")})
        row.status, row.decided_at = row.Status.WITHDRAWN, timezone.now()
        row.save(update_fields=["status", "decided_at", "updated_at"])
        audit.record(member, "membership.erasure_withdrawn", makerspace=space, target=row,
                     meta={"membership_id": row.membership_id, "request_id": row.pk})
    return row


def _open(actor, space, row):
    action = rbac.Action.MANAGE_MEMBERS
    if not rbac.can(actor, action, space.pk):
        raise PermissionDenied()
    rows = MembershipErasureRequest.objects.select_for_update(of=("self",)).select_related("membership__user", "holder")
    row = get_object_or_404(rows, pk=row.pk, makerspace=space)
    if row.membership_id:
        require_member_in_scope(actor, row.membership, action)
    else:
        require_user_in_scope(actor, space.pk, row.holder_id, action)
    if row.status != row.Status.REQUESTED:
        raise ValidationError({"detail": gettext("This request has already been decided.")})
    return row


def reject(actor, row, note):
    note = (note or "").strip()
    with transaction.atomic():
        space = _lock(row.makerspace_id)
        row = _open(actor, space, row)
        if not note:
            raise ValidationError({"note": gettext("Tell the member why their request was rejected.")})
        row.status, row.decision_note = row.Status.REJECTED, note[:500]
        row.decided_by, row.decided_at = actor, timezone.now()
        row.save(update_fields=["status", "decision_note", "decided_by", "decided_at", "updated_at"])
        audit.record(actor, "membership.erasure_rejected", makerspace=space, target=row,
                     meta={"membership_id": row.membership_id, "request_id": row.pk})
        _tell(row)
    return row


def _tell(row):
    """The member reads the decision. A walk-in with only a guest pass has no sign-in: the desk tells them."""
    if row.membership_id:
        from apps.makerspaces.notifications_l4 import notify_erasure_decision
        notify_erasure_decision(row)


def approve(actor, row, note=""):
    if not row.membership_id:
        from apps.makerspaces.guest_erasure import approve_guest
        return approve_guest(actor, row, note)
    from apps.accounts.guest_record import mark_kept
    from apps.accounts.models import User
    with transaction.atomic():
        space = _lock(row.makerspace_id)
        # The space, then the person, then their rows: the one lock order of docs/INVARIANTS.md.
        person = User.objects.select_for_update().get(pk=row.membership.user_id)
        row = _open(actor, space, row)
        # Under the space lock, so a loan or a charge made after the dialog opened still counts.
        if blockers := blockers_for([row], space.pk).get(row.membership.user_id):
            raise ErasureBlocked(blockers)
        membership = MakerspaceMembership.objects.select_for_update().get(pk=row.membership_id)
        if membership.status == "active":
            from apps.makerspaces.membership_revocation import _revoke_locked
            _revoke_locked(actor, membership, space, REASON, self_leave=True)
        # Decision 2264: a gift pledge here would go on asking the person for money. Leaving or being removed
        # from the space does not end it, because giving never needs a membership.
        from apps.accounts.repeating_ends import end_pledges
        end_pledges({membership.user_id}, (space.pk,), actor=actor)
        anonymise(membership)
        row.status, row.decision_note, row.member_note = row.Status.APPROVED, (note or "").strip()[:500], ""
        row.decided_by, row.decided_at = actor, timezone.now()
        row.save()
        audit.record(actor, "membership.erasure_approved", makerspace=space, target=row,
                     meta={"membership_id": membership.pk, "request_id": row.pk})
        mark_kept(person)  # a walk-in only: the daily purge asks (2387)
        _tell(row)
    return row


def erase_space_records(membership):
    """Blank what the space itself wrote about the member: the record, the titles and any imported row.

    Shared with account deletion (`accounts/account_purge_scrub.py`): an imported row kept there would
    put the person's name and contacts back next to the anonymised account.
    """
    from apps.makerspaces.membership_records import clear_record
    from apps.makerspaces.membership_titles import clear_titles
    from apps.makerspaces.models import ImportedMember
    clear_record(membership)
    clear_titles(membership)
    for imported in ImportedMember.objects.filter(membership=membership):
        for field, value in IMPORTED_BLANKS.items():
            setattr(imported, field, value)
        imported.save(update_fields=[*IMPORTED_BLANKS, "updated_at"])


def anonymise(membership):
    """Blank this space's personal data about the membership. Money and audit stay."""
    from apps.makerspaces.models import MemberProfile, MembershipRequest
    erase_space_records(membership)
    profiles = MemberProfile.objects.filter(membership=membership)
    keys = [key for profile in profiles
            for key in (profile.avatar_key, *profile.projects.values_list("image_key", flat=True))]
    profiles.delete()
    from apps.makerspaces.account_profile_purge import release_unnamed
    release_unnamed(keys)
    for request in MembershipRequest.objects.filter(makerspace_id=membership.makerspace_id, user_id=membership.user_id):
        if request.application_answers:
            previous, request.application_answers = request.application_answers, None
            request.save(update_fields=["application_answers", "updated_at"])
            from apps.makerspaces import membership_answer_audit
            membership_answer_audit.record_change(None, request, previous, None, via="erasure")  # fix839: never rewrite untouched columns
    from apps.makerspaces import application_files_erase  # decision 989: the applicant's uploaded documents
    application_files_erase.erase_for_user(membership.makerspace_id, membership.user, reason="erasure")
    from apps.member_answers.purge import erase_for_membership  # join package: durable answers go with the rest
    erase_for_membership(membership, via="erasure")
