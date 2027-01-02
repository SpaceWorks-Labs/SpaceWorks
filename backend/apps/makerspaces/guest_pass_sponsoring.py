"""A member brings a guest, or takes an invitation back, by the address they typed (decisions 2278, 2290).

`invite_guest` and `withdraw_invite` run in the member's request. They look at the sponsor's own rules and at the
addresses this sponsor typed, never at the invited account, so every address costs and answers the same.
`settle_invite` runs in the worker for every invitation: it looks the address up, checks once more that the sponsor
may invite, and creates or ends the pass. It is safe to run twice, and the hourly sweep picks up a missed one.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import APIException

from apps.accounts.models import User
from apps.accounts.staff_identity import account_q
from apps.audit import services as audit
from apps.makerspaces import guest_pass_invites as invites
from apps.makerspaces.constants import SPONSOR_GUEST_INVITES_PER_DAY
from apps.makerspaces.guest_pass_issue import create_pass, day_window, issuing_intent, require_quota, require_sponsor
from apps.makerspaces.guest_pass_policy import GuestPassError, policy_for
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import GuestPass, GuestPassInvite
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
SWEEP_AFTER = timedelta(minutes=5)


def _invite(sponsor, makerspace, address, operation_id, now):
    """The open invitation for this address, and whether the sponsor asked for it anew. Call inside a transaction."""
    makerspace = require_membership_feature_locked(makerspace, "guest_passes")
    policy = policy_for(makerspace)
    key = invites.invite_key(makerspace, address)
    today = invites.todays(sponsor, makerspace, now)
    current = today.filter(invite_key=key, withdrawn_at__isnull=True).first()
    if invites.is_replay(sponsor, makerspace, key, operation_id):
        return current or today.filter(invite_key=key).first(), False
    require_sponsor(sponsor, makerspace, policy, now)
    require_quota(makerspace)
    if invites.places_used(sponsor, makerspace, now) >= policy.max_concurrent_guests_per_sponsor:
        raise GuestPassError("sponsor_limit", gettext("You already have the maximum number of guests."))
    if today.count() >= SPONSOR_GUEST_INVITES_PER_DAY:
        raise GuestPassError("sponsor_daily_invites", gettext("You have sent the most invitations allowed for today."))
    invites.remember(sponsor, makerspace, key, operation_id)
    if current is not None:
        current.settled_at = None
        current.save(update_fields=["settled_at"])
        return current, True
    _start, end, day = day_window(makerspace, now=now)
    return GuestPassInvite.objects.create(
        makerspace=makerspace, invited_by=sponsor, sponsor=sponsor, origin=GuestPassInvite.Origin.MEMBER,
        email=address, invite_key=key, day=day, valid_until=end), True


def invite_guest(sponsor, makerspace, address, *, operation_id=None, now=None):
    with transaction.atomic():
        invite, asked = _invite(sponsor, makerspace, address, operation_id, now or timezone.now())
        if asked:
            queue(invite)


def withdraw_invite(sponsor, makerspace, address, *, now=None):
    """Take today's invitation of this address back. Says nothing, and does nothing to a guest who takes part:
    that one is in the sponsor's list and is withdrawn there."""
    now = now or timezone.now()
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        key = invites.invite_key(makerspace, address)
        invite = invites.open_invites(sponsor, makerspace, now).filter(invite_key=key).first()
        if invite is None:
            return
        invite.withdrawn_at, invite.settled_at = now, None
        invite.save(update_fields=["withdrawn_at", "settled_at"])
        audit.record(sponsor, "membership.guest_invite_withdrawn", makerspace=makerspace, meta={"invite_key": key})
        queue(invite)


def queue(invite):
    transaction.on_commit(lambda: _dispatch(invite.pk))


def _dispatch(invite_id):
    from apps.makerspaces.tasks_membership import settle_guest_invite_task
    from apps.operations.durable_dispatch import resident_delivery
    try:
        # Without a resident worker a pass for today cannot wait for the hourly tick, so it is settled here.
        settle_guest_invite_task.delay(invite_id) if resident_delivery() else settle_guest_invite_task(invite_id)
    except Exception:  # noqa: BLE001 - the invitation stands; the hourly sweep settles it
        logger.warning("guest_invite_settle_failed", extra={"invite_id": invite_id})


def find_account(address):
    if not address:  # blanked because the sponsor deleted their account
        return None
    return User.objects.filter(account_q(), email__iexact=address, is_active=True,
                               retired_at__isnull=True, merged_into__isnull=True).first()


def settle_invite(invite_id, *, now=None):
    """Create, or after a withdrawal end, the pass of one invitation."""
    now = now or timezone.now()
    space_id = GuestPassInvite.objects.filter(pk=invite_id).values_list("makerspace_id", flat=True).first()
    if space_id is None:
        return
    with transaction.atomic():
        makerspace = require_membership_feature_locked(space_id, "guest_passes")
        invite = GuestPassInvite.objects.select_for_update().filter(pk=invite_id, settled_at__isnull=True).first()
        if invite is None:
            return
        if invite.withdrawn_at is not None:
            _end_unused_pass(invite, makerspace)
        elif invite.valid_until > now:
            try:
                _issue(invite, makerspace, find_account(invite.email), now)
            except APIException:
                pass  # the guest, or by now the sponsor, may not: nobody is told, as for an unknown address
        invite.settled_at = now
        invite.save(update_fields=["settled_at"])


def _issue(invite, makerspace, guest, now):
    if guest is None or GuestPass.objects.filter(pk=invite.guest_pass_id, status__in=GuestPass.LIVE_STATUSES).exists():
        return None, False
    sponsor, policy = invite.invited_by, policy_for(makerspace)
    membership = require_sponsor(sponsor, makerspace, policy, now)
    start, end, day = day_window(makerspace, now=now)
    # The pass carries no operation id: one from the sponsor would show, through any other route that looks the id
    # up, that the address has an account. The row lock and `guest_pass` make a second run harmless.
    with transaction.atomic():
        row, created = create_pass(makerspace, guest, GuestPass.Kind.SPONSORED, start, end, day, issuer=sponsor,
                                   sponsor=sponsor, sponsor_membership=membership, policy=policy,
                                   intent=issuing_intent(sponsor, guest, "sponsored", sponsor=sponsor))
    invite.guest_pass = row
    invite.save(update_fields=["guest_pass"])
    return row, created


def _end_unused_pass(invite, makerspace):
    from apps.makerspaces.guest_pass_lifecycle import revoke_pass
    row = GuestPass.objects.filter(pk=invite.guest_pass_id, status__in=GuestPass.LIVE_STATUSES).first()
    if row and not invites.visible_to_sponsor(invite.invited_by, makerspace).filter(pk=row.pk).exists():
        revoke_pass(invite.invited_by, row)


def invite_and_issue(sponsor, makerspace, guest, *, address=None, operation_id=None, now=None):
    """Both halves at once, for a caller that already holds the account. A refusal about the guest is raised after
    the commit, so the invitation still counts."""
    now, refused = now or timezone.now(), None
    with transaction.atomic():
        invite, asked = _invite(sponsor, makerspace, address or getattr(guest, "email", ""), operation_id, now)
        if not asked:
            return getattr(invite, "guest_pass", None), False
        result = None, False
        try:
            if guest is not None:
                result = _issue(invite, invite.makerspace, guest, now)
        except APIException as error:
            refused = error
        invite.settled_at = now
        invite.save(update_fields=["settled_at"])
    if refused is not None:
        raise refused
    return result


def sweep_missed(makerspace, now):
    """Settle what the queue missed since the space is here: after a restore an older one may have been settled."""
    from apps.tenant_migration.space_history import only_from_here

    missed = only_from_here(GuestPassInvite.objects.filter(makerspace=makerspace, settled_at__isnull=True), "created_at").filter(
        Q(created_at__lt=now - SWEEP_AFTER) | Q(withdrawn_at__lt=now - SWEEP_AFTER))
    count = 0
    for invite_id in list(missed.order_by("pk").values_list("pk", flat=True)[:500]):
        try:
            settle_invite(invite_id, now=now)
            count += 1
        except Exception as exc:  # noqa: BLE001 - one row that keeps failing must not stop the others
            note_failure("makerspaces.sweep_missed", exc)
            logger.exception("guest_invite_settle_failed", extra={"invite_id": invite_id})
    return count


def ended_invites(now):
    return GuestPassInvite.objects.filter(valid_until__lte=now)
