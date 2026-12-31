"""Staff give or sell a guest pass by an e-mail address nobody here is tied to (decision 2292b).

No account is looked up: staff get one neutral answer for every such address, and the address is listed as they
typed it. The person finds the invitation in their own guest passes, under the address they confirmed, and accepts
it; only then does the pass exist and does the space see who they are.
"""
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.accounts.address_ownership import confirmed_address
from apps.audit import services as audit
from apps.groupings.eligibility import EligibilityRefused, require as require_eligible
from apps.makerspaces.guest_pass_day import require_on_sale, sell_day_pass
from apps.makerspaces.guest_pass_invites import invite_key, not_a_guest_yet
from apps.makerspaces.guest_pass_issue import day_window, issue_staff_pass, sponsor_membership
from apps.makerspaces.guest_pass_policy import GuestPassError
from apps.makerspaces.guest_pass_sponsoring import queue
from apps.makerspaces.member_unit_scope import is_narrowed
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import DayPassProduct, GuestPassInvite
from apps.makerspaces.serializers_guest_invites import GuestInvitationSerializer

MEMBERS = rbac.Action.MANAGE_MEMBERS


def _open(makerspace, now):
    return GuestPassInvite.objects.filter(makerspace=makerspace, origin=GuestPassInvite.Origin.STAFF, guest_pass=None,
                                          withdrawn_at__isnull=True, valid_until__gt=now)


def listed(actor, makerspace, now=None):
    """What the desk lists: staff offers nobody accepted, and members' invitations whose guest has done nothing yet
    (decision 2335), both as typed. A guest is in no unit, so staff limited to one see none."""
    now = now or timezone.now()
    rows = GuestPassInvite.objects.filter(
        not_a_guest_yet() | Q(origin=GuestPassInvite.Origin.STAFF, guest_pass=None), makerspace=makerspace,
        withdrawn_at__isnull=True, valid_until__gt=now).exclude(email="").select_related("product", "sponsor")
    return rows.none() if is_narrowed(actor, makerspace.pk, MEMBERS) else rows


def for_desk(actor, makerspace, limit):
    """The newest of `listed`, each with `blocked_by`: why its guest cannot accept it, if they cannot."""
    rows = list(listed(actor, makerspace).select_related("product", "sponsor", "invited_by").order_by("-pk")[:limit])
    known = {}  # most offers share a sender and a sponsor
    for row in rows:
        row.blocked_by = ""
        if row.origin == GuestPassInvite.Origin.STAFF:
            key = (row.invited_by_id, row.sponsor_id, bool(row.product_id))
            row.blocked_by = known[key] = known[key] if key in known else blocked_by(makerspace, row)
    return rows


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
        if row.origin == GuestPassInvite.Origin.MEMBER:  # the worker ends the unused pass, if there is one
            row.settled_at = None
            queue(row)
        row.save(update_fields=["withdrawn_at", "settled_at"])
        audit.record(actor, "membership.guest_invite_withdrawn", makerspace=makerspace, meta={"invite_key": row.invite_key})
    return True


def for_person(user, makerspace, now=None):
    """Open invitations for the address this account has confirmed. A typed, unconfirmed one may be someone else's."""
    address, rows = confirmed_address(user), _open(makerspace, now or timezone.now())
    if not address:
        return rows.none()
    return rows.filter(invite_key=invite_key(makerspace, address)).select_related("product", "sponsor", "invited_by")


def for_guest(user, makerspace):
    """`for_person` without what `accept` would refuse: the guest is offered only what they can take."""
    return [row for row in for_person(user, makerspace).order_by("day", "pk") if not blocked_by(makerspace, row)]


class OfferChanged(GuestPassError):
    """409: the price or the pass is not what the person read. The body carries the present offer, to show and ask again."""

    def __init__(self, row):
        super().__init__("offer_changed", gettext("This offer changed since you opened it. Look at it again, then accept."),
                         status_code=409)
        self.detail["offer"] = dict(GuestInvitationSerializer(row).data)


def _require_as_read(row, amount, currency, product_name):
    offer = GuestInvitationSerializer(row).data
    price = Decimal(offer["amount"])
    if (price != amount or (price and currency.upper() != offer["currency"].upper())
            or product_name not in (None, offer["product_name"])):
        raise OfferChanged(row)


def _closed():
    """The one answer for an invitation that cannot be used, whatever the cause (decision 2408)."""
    return GuestPassError("invitation_closed", gettext(
        "This invitation can't be used any more. Ask the people at the space for a new one."), status_code=404)


def blocked_by(makerspace, row):
    """Who stands in the way of an open staff offer: its `sender` lost the right to give passes, the `sponsor` staff
    named may not sponsor any more, or nobody. Only the desk is told which, and nobody is told why."""
    staff = row.invited_by
    if not (staff.is_active and rbac.can(staff, MEMBERS, makerspace.pk)):
        return "sender"
    if row.product_id or row.sponsor is None:  # a sold pass has no sponsor
        return ""
    try:
        sponsor_membership(makerspace, row.sponsor)
        require_eligible(row.sponsor, makerspace, "guest_pass", "", {"purpose": "guest_pass"})
    except (GuestPassError, EligibilityRefused):
        return "sponsor"
    return ""


def accept(user, makerspace, invite_id, *, amount=Decimal(0), currency="", product_name=None):
    """The person takes the pass: it is issued, or sold with its charge, in the name of the staff member who offered it.
    ``amount``, ``currency`` and ``product_name`` are what they read; without an amount they read "free"."""
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        row = for_person(user, makerspace).select_for_update(of=("self",)).filter(pk=invite_id).first()
        if row is None:
            raise _closed()
        staff = row.invited_by
        if blocked_by(makerspace, row):
            raise _closed()
        if row.product_id:  # locked before it is compared, so the price cannot change before the sale
            row.product = DayPassProduct.objects.select_for_update().get(pk=row.product_id)
        _require_as_read(row, amount, currency, product_name)
        if row.product_id:
            guest_pass, _payment = sell_day_pass(staff, makerspace, user, row.product, day=row.day)
        else:
            guest_pass, _created = issue_staff_pass(staff, makerspace, user, day=row.day, sponsor=row.sponsor)
        row.guest_pass = guest_pass
        row.save(update_fields=["guest_pass"])
        audit.record(user, "membership.guest_invite_accepted", makerspace=makerspace, target=guest_pass)
    return guest_pass
