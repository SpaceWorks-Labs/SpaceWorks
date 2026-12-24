"""Decision 223(b): the three ways a guest pass is issued, through one locked creator.

* `issue_sponsored_pass` -- a member brings a guest (present, tenured, within the limits).
* `issue_staff_pass` -- staff (manage_members) issue one directly, optionally naming a sponsor.
* `issue_event_pass` -- the events adapter (lane L1b) calls this for a non-member registrant.
  It is idempotent: a holder who already has a live pass that day gets that pass back.

Every path runs inside `transaction.atomic()` under the makerspace lock
(`require_membership_feature_locked`), so concurrent issuance cannot overshoot a sponsor's
guest limit or a daily cap. A pass is never a `MakerspaceMembership`.
"""
from django.utils.translation import gettext
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.makerspaces import guest_pass_invites
from apps.makerspaces.community_policy import CommunityError
from apps.makerspaces.limits import check_quota
from apps.makerspaces.guest_pass_policy import GuestPassError, frozen_entitlements, policy_for
from apps.makerspaces.guest_pass_queries import visit_summary
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.membership_features import require_membership_feature_locked
from apps.makerspaces.models import GuestPass, MakerspaceMembership
from apps.makerspaces.platform import module_enabled


def day_window(makerspace, day=None, now=None):
    """`(valid_from, valid_until, pass_date)` for one makerspace-local calendar day (today by default)."""
    now = now or timezone.now()
    today = to_local(makerspace, now).date()
    day = day or today
    if day < today:
        raise GuestPassError("pass_day_in_past", gettext("A pass cannot start on a day that has already passed."))
    start, end = local_day_bounds(makerspace, day)
    return (max(start, now) if day == today else start), end, day


def event_window(starts_at, ends_at, return_hours=0):
    """An event pass runs from one hour before the start to the end plus the equipment-return buffer."""
    return starts_at - timedelta(hours=1), ends_at + timedelta(hours=return_hours or 0)


def check_holder(holder, makerspace):
    """A pass holder is an unrestricted person account that is not already a member here."""
    if (getattr(holder, "account_kind", None) != "member" or not holder.is_active
            or holder.access_status != "active" or holder.retired_at is not None
            or getattr(holder, "merged_into_id", None) is not None):
        raise GuestPassError("guest_not_eligible", gettext("That account cannot receive a guest pass."))
    if MakerspaceMembership.objects.filter(makerspace=makerspace, user=holder, status="active").exists():
        raise GuestPassError("already_member", gettext("This person is already a member and does not need a pass."))
    from apps.makerspaces.minors_guard import require_minor_clearance  # decision 223 (k)
    require_minor_clearance(holder, makerspace, "guest_pass")


def _check_visit_cap(holder, makerspace, policy):
    if policy.hard_visit_cap and visit_summary(holder, makerspace)["hard_cap_reached"]:
        raise GuestPassError("visit_cap_reached", gettext("This guest has reached the visit limit; membership is required."))


def _check_guest(holder, makerspace, policy):
    check_holder(holder, makerspace)
    _check_visit_cap(holder, makerspace, policy)


def issuing_intent(actor, holder, operation, *, day=None, sponsor=None, product=None):
    """Freeze caller intent rather than mutable prices, caps or the current clock."""
    return {"actor_id": actor.pk if actor else None, "holder_id": getattr(holder, "pk", None),
            "operation": operation, "day": day.isoformat() if day else None,
            "sponsor_id": sponsor.pk if sponsor else None, "product_id": product.pk if product else None}


def replay_pass(makerspace, holder, operation_id, *, intent):
    """The pass an earlier call with this `operation_id` already created, or None.

    Checked BEFORE the window, holder and cap guards: a retry after a lost response must get the same
    pass back, not "sold out" because the first call itself used the last seat. The same id used for a
    different holder is a client bug and answers 409.
    """
    if not operation_id:
        return None
    existing = GuestPass.objects.filter(makerspace=makerspace, operation_id=operation_id).first()
    if existing is None:
        return None
    if existing.holder_id != getattr(holder, "pk", None) or existing.issuing_intent != intent:
        raise GuestPassError("operation_id_reused", gettext("That operation id belongs to a different record."),
                             status_code=409)
    return existing


def create_pass(makerspace, holder, kind, valid_from, valid_until, pass_date, *, issuer, sponsor=None,
                sponsor_membership=None, product=None, operation_id=None, policy=None, template=None, intent=None):
    """The single creator. Call inside the locked transaction; returns `(pass, created)`."""
    if sponsor is not None or issuer == holder:  # decision 977: Who can host / self-issue a day pass; staff issue bypasses
        from apps.groupings.eligibility import require as require_eligible
        require_eligible(sponsor or holder, makerspace, "guest_pass", "", {"purpose": "guest_pass"})
    policy = policy or policy_for(makerspace)
    intent = intent or issuing_intent(issuer, holder, kind, day=pass_date, sponsor=sponsor, product=product)
    existing = replay_pass(makerspace, holder, operation_id, intent=intent)
    if existing is not None:
        return existing, False
    sponsored = intent["operation"] == "sponsored"
    if not sponsored:
        _check_guest(holder, makerspace, policy)
    # Member sponsors must see the space's quota refusal regardless of who is invited.
    check_quota(makerspace, "guest_passes", adding=1)  # managed fair-use; a no-op on self-host
    if sponsored:
        if holder is None:
            return None, False
        if sponsor.pk == holder.pk:
            raise GuestPassError("guest_not_eligible", gettext("You cannot sponsor yourself."))
        _check_guest(holder, makerspace, policy)
    try:
        with transaction.atomic():
            row = GuestPass.objects.create(
                makerspace=makerspace, holder=holder, kind=kind, valid_from=valid_from, valid_until=valid_until,
                pass_date=pass_date, sponsor=sponsor, sponsor_membership=sponsor_membership, product=product,
                entitlements=frozen_entitlements(policy, template), issued_by=issuer, operation_id=operation_id,
                issuing_intent=intent,
            )
    except IntegrityError as exc:
        raise GuestPassError("pass_exists_today", gettext("This guest already has a pass for that day.")) from exc
    audit.record(issuer, "membership.guest_pass_issued", makerspace=makerspace, target=row,
                 meta={"kind": kind, "holder_id": holder.pk, "sponsor_id": sponsor.pk if sponsor else None})
    from apps.makerspaces.notifications_guest_passes import notify_pass_issued
    notify_pass_issued(row)
    return row, True


def _sponsor_membership(sponsor, makerspace, policy, now):
    membership = MakerspaceMembership.objects.filter(
        makerspace=makerspace, user=sponsor, status="active", user__is_active=True, user__access_status="active",
    ).first()
    if membership is None:
        raise GuestPassError("sponsor_not_member", gettext("Only an active member can bring a guest."), status_code=403)
    since = membership.activated_at or membership.created_at
    if since > now - timedelta(days=policy.sponsor_min_tenure_days):
        raise GuestPassError("sponsor_tenure", gettext("You have not been a member long enough to bring a guest."))
    return membership


def _sponsor_present(sponsor, makerspace):
    if not module_enabled(makerspace, "presence"):
        return True
    from apps.presence.services import current_session
    return current_session(sponsor, makerspace) is not None


def _concurrent_guests(sponsor, makerspace, now):
    return guest_pass_invites.places_used(sponsor, makerspace, now)


def issue_sponsored_pass(sponsor, makerspace, guest, *, address=None, operation_id=None, now=None):
    """Issue for today, or check sponsor admission alone when no guest account resolved.

    The invitation of `address` is remembered either way, also when the guest is refused, so the sponsor's
    limit and a reused operation id answer the same for every address (`guest_pass_invites`).
    """
    now = now or timezone.now()
    key = guest_pass_invites.invite_key(makerspace, address or getattr(guest, "email", ""))
    refused = None
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        policy = policy_for(makerspace)
        intent = issuing_intent(sponsor, guest, "sponsored", sponsor=sponsor)
        replayed = guest_pass_invites.is_replay(sponsor, makerspace, key, operation_id)
        replay = replay_pass(makerspace, guest, operation_id, intent=intent)
        if replay is not None:
            return replay, False
        if replayed:
            return None, False
        membership = _sponsor_membership(sponsor, makerspace, policy, now)
        if policy.sponsor_must_be_present and not _sponsor_present(sponsor, makerspace):
            raise GuestPassError("sponsor_presence_required", gettext("Check in at the space before bringing a guest."))
        if _concurrent_guests(sponsor, makerspace, now) >= policy.max_concurrent_guests_per_sponsor:
            raise GuestPassError("sponsor_limit", gettext("You already have the maximum number of guests."))
        start, end, day = day_window(makerspace, now=now)
        guest_pass_invites.remember(sponsor, makerspace, key, operation_id)
        try:
            with transaction.atomic():
                result = create_pass(makerspace, guest, GuestPass.Kind.SPONSORED, start, end, day, issuer=sponsor,
                                     sponsor=sponsor, sponsor_membership=membership, operation_id=operation_id,
                                     policy=policy, intent=intent)
        except (CommunityError, GuestPassError) as error:
            if isinstance(error, GuestPassError) and error.error_code not in guest_pass_invites.GUEST_SIDE:
                raise
            refused = error  # raised after the commit, so the invitation still counts
    if refused is not None:
        raise refused
    return result


def issue_staff_pass(actor, makerspace, holder, *, day=None, sponsor=None, operation_id=None, now=None):
    """Staff (manage_members) issue a free pass directly; a named sponsor makes it a sponsored pass.

    Staff are not held to the sponsor's tenure, presence or guest limit (they are the override),
    but the sponsor must still be an active member of this space.
    """
    now = now or timezone.now()
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        policy = policy_for(makerspace)
        intent = issuing_intent(actor, holder, "staff", day=day, sponsor=sponsor)
        replay = replay_pass(makerspace, holder, operation_id, intent=intent)
        if replay is not None:
            return replay, False
        membership = None
        if sponsor is not None:
            membership = MakerspaceMembership.objects.filter(
                makerspace=makerspace, user=sponsor, status="active").first()
            if membership is None:
                raise GuestPassError("sponsor_not_member", gettext("The sponsor must be an active member."))
        start, end, pass_day = day_window(makerspace, day, now)
        kind = GuestPass.Kind.SPONSORED if sponsor is not None else GuestPass.Kind.DAY
        return create_pass(makerspace, holder, kind, start, end, pass_day, issuer=actor, sponsor=sponsor,
                           sponsor_membership=membership, operation_id=operation_id, policy=policy, intent=intent)


def issue_event_pass(makerspace, holder, valid_from, valid_until, *, issuer=None, operation_id=None):
    """Called by the events adapter (lane L1b). Returns the pass; an existing live pass that day is reused.

    `valid_from`/`valid_until` come from `event_window(...)`. `issuer` is the checking-in staff
    member, or None for an automatic issue at registration.
    """
    with transaction.atomic():
        makerspace = require_membership_feature_locked(makerspace, "guest_passes")
        policy = policy_for(makerspace)
        pass_date = to_local(makerspace, valid_from).date()
        live = GuestPass.objects.filter(
            makerspace=makerspace, holder=holder, pass_date=pass_date, status__in=GuestPass.LIVE_STATUSES,
        ).first()
        if live is not None:
            return live, False
        return create_pass(makerspace, holder, GuestPass.Kind.EVENT, valid_from, valid_until, pass_date,
                           issuer=issuer, operation_id=operation_id, policy=policy)


def sponsor_guests(sponsor, makerspace):
    """The sponsor's guests who took part: name, date, status only (decision 223 privacy; the view trims the rest)."""
    return guest_pass_invites.visible_to_sponsor(sponsor, makerspace).select_related("holder").order_by("-pk")
