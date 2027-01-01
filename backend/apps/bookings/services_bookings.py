'''Audited mutation boundary for bookings and their lifecycle.'''

from django.utils.translation import gettext
from apps.accounts.account_kind_guards import require_member_account
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from apps.audit import services as audit
from apps.accounts.account_obligations import lock_owner_for
from apps.bookings import notifications
from apps.bookings.answer_disclosure import stored_form_answers
from apps.bookings.exceptions import BookingInvalidTransition
from apps.bookings.models import BookableSpace, Booking
from apps.core.lock_order import lock_domain_parent
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module_locked
from apps.bookings.submission_replay import matching_pending, replay_booking, save_result


def _locked_space(space_id):
    from apps.tenant_migration.gate_runtime import assert_write_allowed
    candidate = BookableSpace.objects.only("makerspace_id").get(pk=space_id)
    assert_write_allowed(candidate.makerspace_id)
    locked = lock_domain_parent((candidate.makerspace_id,), BookableSpace.objects.all(), role="write").get(pk=space_id)
    locked.makerspace = require_module_locked(locked.makerspace_id, "bookings")
    return locked


def _validate(booking):
    for field in ('starts_at', 'ends_at'):
        value = getattr(booking, field)
        if value is not None and timezone.is_naive(value):
            raise serializers.ValidationError({field: gettext('Datetime must include a timezone offset.')})
    try:
        booking.full_clean(validate_unique=False, validate_constraints=False)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
        raise serializers.ValidationError(detail) from exc
    if booking.ends_at <= booking.starts_at:
        raise serializers.ValidationError(
            {'ends_at': gettext('End time must be after start time.')}
        )


def _audit(space, actor, action, target, meta=None):
    return audit.record(
        actor,
        action,
        makerspace=space.makerspace,
        target=target,
        meta=meta or {},
    )


def _require_certification(space, member, actor, override_reason):
    """Gate a member's booking on a machine access grant (decision 319), when the space names a type.

    Imported lazily for resources linked to a machine or type, so a bookings-only
    deployment with neither never needs the machines module.
    """
    if member is None or not (space.machine_id or space.machine_type_id):
        return
    from apps.machines.access_grants import require_access, require_type_access
    from apps.makerspaces.platform import module_enabled
    if not module_enabled(space.makerspace, "machines"):
        return  # a bookings-only space is never gated by a module it does not have

    # The override reason is retired: staff simply grant access (audited) instead of overriding.
    if space.machine_id:
        require_access(member, space.machine)
    else:
        require_type_access(member, space.makerspace, space.machine_type)


def _refresh(instance):
    instance.refresh_from_db()
    return instance


@transaction.atomic
def create_booking(
    space, *, starts_at, ends_at, member=None, name=None, email=None, phone=None,
    custom_answers=None, note='', actor=None, certification_override_reason='',
    price_confirmation=None, replaces=None, house=False, organization=None,
    submission=None, event_id=None, check_price=None, defer_notice=False,
):
    """`price_confirmation`: a staff preview digest verified after locked admission
    (`staff_price_confirmation`); a stale one raises 409 before anything is written.
    `replaces`: the locked rejected/cancelled booking this one replaces
    (`services_replacement`); its own debt and history are left untouched.
    `house` (decision 223 (h)): a staff-only booking with no member booker, no charge and no
    plan hours; it needs `manage_reservations` and is confirmed straight away."""
    if house and (member is not None or actor is None or replaces is not None):
        raise serializers.ValidationError({'house': gettext('A house booking has no member and needs a staff actor.')})
    if member is not None:
        require_member_account(member)
    from apps.bookings.admission import admission_status, validate_admission
    from apps.encryption.write_fence import assert_mapped_write_allowed

    assert_mapped_write_allowed(space.makerspace_id)
    locked_space = _locked_space(space.pk)
    member = lock_owner_for(actor, locked_space.makerspace_id, member)
    if house:
        from .booking_authority import require
        require(actor, locked_space, "manage_reservations")
    elif organization is not None or (actor is not None and getattr(member, "pk", None) != actor.pk):
        from .booking_authority import require
        from .access import require_member_booked_for
        from apps.makerspaces.member_unit_scope import require_user_in_scope
        from apps.makerspaces.models import MakerspaceMembership
        require(actor, locked_space, "manage_reservations")
        if member is None or not MakerspaceMembership.objects.filter(
            makerspace_id=locked_space.makerspace_id, user=member, status="active",
        ).exists():
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(gettext("Staff booking requires an active local member."))
        require_user_in_scope(actor, locked_space.makerspace_id, member.pk, "manage_bookings")
        require_member_booked_for(actor, member, locked_space.makerspace)
        if organization is not None:
            from .organization_booking import validate_organization_contact
            validate_organization_contact(locked_space, organization, member)
    if prior := replay_booking(locked_space, submission, member):
        return prior
    now = timezone.now()
    status = Booking.Status.CONFIRMED if house else admission_status(locked_space)
    if house:
        name = (name or '').strip() or gettext('House booking')
        email, phone = actor.email or f'house+{locked_space.makerspace_id}@spaceworks.invalid', ''
    elif member is not None:
        name = member.display_name or member.get_full_name() or member.username
        email = member.email
        phone = member.phone
    booking = Booking(
        space=locked_space,
        member=member,
        name=(name or '').strip(),
        email=(email or '').strip().lower(),
        phone=(phone or '').strip(),
        starts_at=starts_at,
        ends_at=ends_at,
        note=note,
        status=status,
        is_house=house,
    )
    validate_admission(locked_space, booking, now=now, actor=actor,
                       override_reason=certification_override_reason)
    booking.custom_answers = stored_form_answers(locked_space.custom_form, custom_answers)
    require_module_locked(locked_space.makerspace, 'bookings')
    if not house and (actor is None or (member is not None and actor.pk == member.pk)):  # decision 977: Who can use
        from apps.groupings.eligibility import require as require_eligible
        require_eligible(member, locked_space.makerspace, 'booking', f'room:{locked_space.pk}',
                         {'starts_at': starts_at, 'purpose': 'event'})
    if check_price is not None:
        check_price(locked_space)
    if submission is None and status == Booking.Status.PENDING and replaces is None and organization is None:
        if prior := matching_pending(booking, event_id):
            return prior
    limits.check_quota(locked_space.makerspace, 'bookings', adding=1)
    # Decision 221(d): serialise this member's term allowance BEFORE any quote reads it, so the
    # price verified/frozen below is the price the ledger row written after the save matches.
    from apps.bookings import included_hours
    exempt = included_hours.event_venue_exempt(locked_space, member, actor, replaces)
    # Decision 223 (k): an organization's partner-event booking draws nothing from its contact's plan hours.
    exempt = exempt or organization is not None
    included_hours.lock_term(locked_space.makerspace, member, locked_space, starts_at)
    if organization is not None:  # B13: the organization's hours bank is locked before any quote reads it
        from apps.bookings import organization_hours
        organization_hours.lock_bank(locked_space.makerspace, organization)
    verified = None
    if price_confirmation is not None:
        from apps.bookings.staff_price_confirmation import verify
        verified = verify(locked_space, member, starts_at, ends_at, price_confirmation, exempt, organization)
    if status == Booking.Status.PENDING:
        # L15 (#159): approval charges the price quoted now, never a re-quote.
        from apps.bookings.service_payments import requested_snapshot
        booking.pricing_snapshot = requested_snapshot(booking, priced=verified, exempt=exempt, organization=organization)
    booking.replaces = replaces
    booking.save()
    if organization is not None:
        from apps.bookings.organization_booking import link_organization
        link_organization(booking, organization, member, actor)
    _audit(
        locked_space,
        actor,
        'booking.created',
        booking,
        {'booking_id': booking.pk, 'status': status},
    )
    if house:
        _audit(locked_space, actor, 'booking.house_created', booking, {'booking_id': booking.pk})
    elif defer_notice:  # a series sends them after its commit, so mail work does not hold the space
        transaction.on_commit(lambda row=booking: notifications.notify_booking_status(row, 'created'), robust=True)
    else:
        notifications.notify_booking_status(booking, 'created')
    from apps.bookings.included_hours_ledger import consume
    consume(booking, actor=actor, exempt=exempt)  # pending holds its hours too; reject/cancel give them back
    if status == Booking.Status.CONFIRMED:
        from apps.bookings.service_payments import create_for_confirmed_booking
        create_for_confirmed_booking(booking, actor, priced=verified)
    save_result(locked_space, submission, {"booking_id": booking.pk})
    return _refresh(booking)
def _locked_booking(booking, *, lock_owner=False, viewer=None):
    from apps.encryption.write_fence import assert_mapped_write_allowed
    assert_mapped_write_allowed(booking.space.makerspace_id)
    space = _locked_space(booking.space_id)
    if lock_owner:
        candidate = Booking.objects.select_related("member").get(pk=booking.pk, space=space)
        owner = lock_owner_for(viewer, space.makerspace_id, candidate.member)
    locked = Booking.objects.select_for_update().get(pk=booking.pk)
    if locked.space_id != space.pk:
        raise BookingInvalidTransition(gettext("Booking no longer belongs to this space."), code="booking_space_mismatch")
    if lock_owner:
        if locked.member_id != getattr(owner, "pk", None):
            raise BookingInvalidTransition(gettext("Write scope changed. Retry the whole command."))
        locked.member = owner
    return space, locked


@transaction.atomic
def approve_booking(booking, *, actor):
    space, locked = _locked_booking(booking)
    from .booking_authority import require
    require(actor, space, "manage_reservations")
    if locked.status != Booking.Status.PENDING:
        raise BookingInvalidTransition(
            gettext("Cannot transition booking from %(from)s to confirmed.") % {"from": locked.status},
            code="booking_status_conflict",
        )
    from apps.bookings.admission import validate_admission
    now = timezone.now()
    if locked.ends_at <= now:
        raise BookingInvalidTransition(gettext("Ended bookings cannot be approved."), code="booking_ended")
    validate_admission(space, locked, now=now, actor=actor, check_conflict=True, at_approval=True)
    locked.status = Booking.Status.CONFIRMED
    locked.calendar_sequence += 1
    locked.calendar_updated_at = timezone.now()
    locked.save(update_fields=['status', 'calendar_sequence', 'calendar_updated_at'])
    _audit(
        space,
        actor,
        'booking.approved',
        locked,
        {
            'booking_id': locked.pk,
            'old_status': Booking.Status.PENDING,
            'new_status': Booking.Status.CONFIRMED,
        },
    )
    notifications.notify_booking_status(locked, 'confirmed')
    from apps.bookings.service_payments import create_for_confirmed_booking

    create_for_confirmed_booking(locked, actor, approval=True)
    from .event_link_notices import booking_changed
    booking_changed(locked, 'confirmed')  # decision 223 G4: the event's organizers hear the venue is confirmed
    return _refresh(locked)


@transaction.atomic
def reject_booking(booking, *, actor, reason=""):
    from .services_decisions import clean_reason
    reason = clean_reason(reason, required=True)
    space, locked = _locked_booking(booking)
    from .booking_authority import require
    require(actor, space, "manage_reservations")
    if locked.status != Booking.Status.PENDING:
        raise BookingInvalidTransition(
            gettext("Cannot transition booking from %(from)s to rejected.") % {"from": locked.status},
            code="booking_status_conflict",
        )
    locked.status = Booking.Status.REJECTED
    locked.decision_reason = reason
    locked.calendar_sequence += 1
    locked.calendar_updated_at = timezone.now()
    locked.save(update_fields=['status', 'decision_reason', 'calendar_sequence', 'calendar_updated_at'])
    _audit(
        space,
        actor,
        'booking.rejected',
        locked,
        {
            'booking_id': locked.pk,
            'old_status': Booking.Status.PENDING,
            'new_status': Booking.Status.REJECTED,
            'reason': reason,
        },
    )
    notifications.notify_booking_status(locked, 'rejected')
    from .included_hours_ledger import release
    release(locked, actor)
    from .event_link_notices import booking_changed
    booking_changed(locked, 'rejected')
    return _refresh(locked)


# Explicit compatibility exports; lifecycle policy is kept in its own module.
from apps.bookings.services_transitions import (  # noqa: E402,F401
    cancel_booking, complete_booking, mark_no_show,
)
