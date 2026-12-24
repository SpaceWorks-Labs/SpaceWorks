"""Staff give or sell a guest pass by an e-mail address nobody here is tied to (decision 2292b).

No account is looked up: staff get one neutral answer for every such address, and the address is listed as they
typed it. The person finds the invitation in their own guest passes, under the address they confirmed, and accepts
it; only then does the pass exist and does the space see who they are.
"""
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.accounts.address_ownership import confirmed_address
from apps.audit import services as audit
from apps.makerspaces.guest_pass_day import require_on_sale, sell_day_pass
from apps.makerspaces.guest_pass_invites import invite_key
from apps.makerspaces.guest_pass_issue import day_window, issue_staff_pass, sponsor_membership
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.member_unit_scope import is_narrowed
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import GuestPassInvite

MEMBERS = rbac.Action.MANAGE_MEMBERS


def _open(makerspace, now):
    return GuestPassInvite.objects.filter(makerspace=makerspace, origin=GuestPassInvite.Origin.STAFF, guest_pass=None,
                                          withdrawn_at__isnull=True, valid_until__gt=now)


def listed(actor, makerspace, now=None):
    """What the desk lists. A guest is in no unit, so staff limited to one see none."""
    rows = _open(makerspace, now or timezone.now()).select_related("product", "sponsor")
    return rows.none() if is_narrowed(actor, makerspace.pk, MEMBERS) else rows


def invite(actor, makerspace, address, *, day=None, sponsor=None, product=None, now=None):
    """Keep the invitation. The same address, day and offer again changes nothing."""
    now = now or timezone.now()
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "day_passes" if product else "guest_passes")
        # What staff would be told about their own offer, before anything about the address.
        sponsor_membership(makerspace, sponsor)
        if product is not None:
            require_on_sale(makerspace, product)
        _start, end, pass_day = day_window(makerspace, day, now)
        key = invite_key(makerspace, address)
        row, created = GuestPassInvite.objects.get_or_create(
            makerspace=makerspace, invited_by=actor, origin=GuestPassInvite.Origin.STAFF, invite_key=key, day=pass_day,
            guest_pass=None, withdrawn_at=None,
            defaults={"email": address, "valid_until": end, "sponsor": sponsor, "product": product, "settled_at": now})
        if not created and (row.sponsor_id, row.product_id) == (getattr(sponsor, "pk", None), getattr(product, "pk", None)):
            return row
        row.sponsor, row.product = sponsor, product
        row.save(update_fields=["sponsor", "product"])
        audit.record(actor, "membership.guest_invited_by_staff", makerspace=makerspace,
                     meta={"invite_key": key, "sold": product is not None})
    return row


def withdraw(actor, makerspace, invite_id):
    now = timezone.now()
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        row = listed(actor, makerspace, now).select_for_update(of=("self",)).filter(pk=invite_id).first()
        if row is None:
            return False
        row.withdrawn_at = now
        row.save(update_fields=["withdrawn_at"])
        audit.record(actor, "membership.guest_invite_withdrawn", makerspace=makerspace, meta={"invite_key": row.invite_key})
    return True


def for_person(user, makerspace, now=None):
    """Open invitations for the address this account has confirmed. A typed, unconfirmed one may be someone else's."""
    address, rows = confirmed_address(user), _open(makerspace, now or timezone.now())
    if not address:
        return rows.none()
    return rows.filter(invite_key=invite_key(makerspace, address)).select_related("product", "sponsor", "invited_by")


def accept(user, makerspace, invite_id):
    """The person takes the pass: it is issued, or sold with its charge, in the name of the staff member who offered it."""
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        row = for_person(user, makerspace).select_for_update(of=("self",)).filter(pk=invite_id).first()
        if row is None:
            raise GuestPassError("invitation_closed", gettext("This invitation is no longer open."), status_code=404)
        staff = row.invited_by
        if not (staff.is_active and rbac.can(staff, MEMBERS, makerspace.pk)):
            raise GuestPassError("invitation_closed", gettext("This invitation is no longer open."), status_code=404)
        if row.product_id:
            guest_pass, _payment = sell_day_pass(staff, makerspace, user, row.product, day=row.day)
        else:
            guest_pass, _created = issue_staff_pass(staff, makerspace, user, day=row.day, sponsor=row.sponsor)
        row.guest_pass = guest_pass
        row.save(update_fields=["guest_pass"])
        audit.record(user, "membership.guest_invite_accepted", makerspace=makerspace, target=guest_pass)
    return guest_pass
