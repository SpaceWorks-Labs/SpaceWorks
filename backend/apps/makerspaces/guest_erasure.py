"""Erasure requests of a walk-in who holds or held a guest pass and was never a member here (decision 2363).

Nothing new deletes data: approval runs the per-space scrub of account deletion, and hands the person's record to the
account purge only when it is a walk-in contact without a sign-in that no other space or organization knows. Payments
and the audit log stay, as they do for a member.
"""
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.audit import services as audit
from apps.makerspaces import membership_erasure as member_erasure
from apps.makerspaces.models import GuestPass, MakerspaceMembership, MembershipErasureRequest


def record_guest_erasure(actor, space, holder, reason):
    """Staff enter the request; the person has no account to ask with."""
    try:
        with transaction.atomic():
            space = member_erasure._lock(space.pk)
            row = MembershipErasureRequest.objects.create(makerspace=space, holder=holder, member_note=reason)
            audit.record(actor, "membership.erasure_recorded", makerspace=space, target=row,
                         meta={"request_id": row.pk, "reason": reason})
    except IntegrityError as exc:
        raise ValidationError({"detail": gettext("An erasure request is already open.")}) from exc
    return row


def approve_guest(actor, row, note=""):
    from apps.accounts.account_purge_objects import drain
    from apps.accounts.address_ownership import OwnAddresses
    from apps.accounts.account_purge_scrub import scrub_tenant
    from apps.accounts.repeating_ends import end_repeating
    from apps.accounts.staff_identity import actor_ids_for
    from apps.encryption.write_fence import lock_shared_pii_fences
    from apps.events.profile_photos.purge_scope import presentation_purge_scope
    from apps.integrations.notification_privacy import lock_account_deliveries

    aliases = actor_ids_for(row.holder)
    with presentation_purge_scope(row.makerspace_id, profile_owners=aliases) as clear_presentations, transaction.atomic():
        lock_shared_pii_fences((row.makerspace_id,))  # the order of the account purge: fences, then the space
        space = member_erasure._lock(row.makerspace_id)
        row = member_erasure._open(actor, space, row)
        holder = User.objects.select_for_update(no_key=True).get(pk=row.holder_id)
        if MakerspaceMembership.objects.filter(makerspace=space, user_id__in=aliases).exists():
            raise ValidationError({"code": "became_member", "detail": gettext(
                "This person is a member now. Reject this request and record a new one from their member page.")})
        if actor_ids_for(holder) != aliases:
            raise ValidationError({"detail": gettext("This person's record has just changed. Try again.")})
        if blockers := member_erasure.blockers_for([row], space.pk).get(holder.pk):
            raise member_erasure.ErasureBlocked(blockers)
        from apps.makerspaces.guest_pass_lifecycle import revoke_pass
        for live in GuestPass.objects.filter(makerspace=space, holder_id__in=aliases, status__in=GuestPass.LIVE_STATUSES):
            revoke_pass(actor, live)
        lock_account_deliveries(aliases, space.pk, purge_push=True)
        clear_presentations(None)
        own, label = OwnAddresses(holder), "deleted_" + uuid4().hex
        end_repeating(aliases, (space.pk,), actor=actor, own=own)
        scrub_tenant(holder, space.pk, username=label, own=own)
        gone = _only_known_here(holder, space.pk)
        if gone:
            now = timezone.now()
            holder.is_active, holder.deletion_username = False, label
            holder.deletion_requested_at = holder.deletion_purge_after = now  # the next daily purge finishes the record
            holder.save(update_fields=["is_active", "deletion_username", "deletion_requested_at", "deletion_purge_after"])
        row.status, row.decision_note, row.member_note = row.Status.APPROVED, (note or "").strip()[:500], ""
        row.decided_by, row.decided_at = actor, timezone.now()
        row.save()
        audit.record(actor, "membership.erasure_approved", makerspace=space, target=row,
                     meta={"request_id": row.pk, "record_removed": gone})
    drain(holder, space.pk)
    return row


def scrub_guests(makerspace_id, holder_ids):
    """The scrub of an approved guest erasure once more, after a restore brought older rows back."""
    from apps.accounts.account_purge_scrub import scrub_tenant
    from apps.accounts.address_ownership import OwnAddresses
    for holder in User.objects.filter(pk__in=holder_ids).order_by("pk"):
        scrub_tenant(holder, makerspace_id, username="deleted_" + uuid4().hex, own=OwnAddresses(holder))


def _only_known_here(holder, makerspace_id):
    """A walk-in contact without a sign-in that nothing outside this space refers to. In doubt the record stays."""
    from apps.accounts.account_deletion_discovery import alias_tenant_ids, organization_ids
    from apps.accounts.models import SocialIdentity
    return bool(holder.is_walk_in and holder.account_kind == "member" and not holder.has_usable_password()
                and not holder.email_verified_at and not holder.deletion_requested_at
                and not SocialIdentity.objects.filter(user=holder).exists()
                and not organization_ids(holder) and alias_tenant_ids(holder) <= {makerspace_id})
