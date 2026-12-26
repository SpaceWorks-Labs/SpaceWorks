'''Audited mutation boundary for bookable spaces.'''

from django.conf import settings
from django.utils.translation import gettext
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from rest_framework import serializers

from apps.bookings.exceptions import (
    BookerNamesRequiresAvailability,
    BookingInvalidTransition,
    SpaceHasLiveBookings,
    SpaceStale,
)
from apps.bookings.models import BookableSpace
from apps.forms_schema.collectable import saved_form
from apps.core.lock_order import lock_domain_parent, lock_makerspace
from apps.bookings.constants import LIVE_BOOKING_STATUSES
from apps.makerspaces.constants import MACHINE_TIME_BOOKING_FEATURE


SPACE_FIELDS = frozenset(
    {
        'name', 'kind', 'description', 'capacity', 'location', 'is_public',
        'show_public_availability', 'show_public_booker_names',
        'custom_form', 'requester_notifications_enabled', 'payment_amount',
        'machine_type', 'machine',
    }
)


def _machine_type(makerspace, value):
    """Resolve the optional certification link: this space's own type or a built-in.

    The link is what makes `machines.certifications` gate a booking, so it can only be
    SET while `machines` is installed (clearing it is always allowed). A type id from
    another makerspace answers like an unknown one, so ids cannot be probed.
    """
    if value is None:
        return None
    from apps.machines.models import MachineType
    from apps.makerspaces.guards import require_module

    require_module(makerspace, 'machines')
    machine_type = MachineType.objects.filter(
        Q(makerspace__isnull=True) | Q(makerspace=makerspace), pk=value
    ).first()
    if machine_type is None:
        raise serializers.ValidationError({'machine_type': gettext('Unknown machine type.')})
    return machine_type


def _machine(makerspace, value, current_space_id=None):
    """Machine time booking (`machines.time_booking`, MI-43): this resource IS one machine.

    Setting it needs the switch (clearing never does), one live resource per machine, and
    the machine's type becomes the space's certification link.
    """
    if value is None:
        return None
    from apps.machines.models import Machine
    from apps.makerspaces.guards import require_feature

    require_feature(makerspace, MACHINE_TIME_BOOKING_FEATURE)
    machine = Machine.objects.filter(makerspace=makerspace, is_active=True, pk=value).select_related(
        'machine_type').first()
    if machine is None:
        raise serializers.ValidationError({'machine': gettext('Unknown machine.')})
    taken = BookableSpace.objects.filter(machine=machine, is_active=True).exclude(pk=current_space_id)
    if taken.exists():
        raise serializers.ValidationError({'machine': gettext('This machine already has a bookable resource.')})
    return machine


def require_no_live_bookings(space):
    """Typed 409 naming the pending/confirmed bookings that have not ended yet."""
    from django.utils import timezone
    from apps.bookings.models import Booking
    rows = Booking.objects.filter(
        space=space, status__in=LIVE_BOOKING_STATUSES,
        ends_at__gt=timezone.now(),
    )
    total = rows.count()
    if total:
        raise SpaceHasLiveBookings(list(rows.order_by('starts_at', 'pk').values_list('pk', flat=True)[:20]), total)


def _canonical_form(value, *, stored=None):
    try:
        return saved_form(value, stored=stored)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({'custom_form': exc.messages}) from exc


def _validate(instance):
    try:
        instance.full_clean(validate_unique=False, validate_constraints=False)
    except DjangoValidationError as exc:
        detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
        raise serializers.ValidationError(detail) from exc


def _validate_public_visibility(instance):
    if (
        instance.show_public_booker_names
        and not instance.show_public_availability
    ):
        raise BookerNamesRequiresAvailability()


def _audit(space, actor, action, target, audit_service, meta=None):
    return audit_service.record(
        actor,
        action,
        makerspace=space.makerspace,
        target=target,
        meta=meta or {},
    )


def _type_booking_defaults(makerspace, machine_type):
    if machine_type is None:
        return {}
    from apps.machines.type_setup import booking_defaults
    return booking_defaults(makerspace.pk, machine_type.pk)


def _require_price_authority(actor, makerspace_id):
    """Decision 2301: every unit's members pay a room's price; the room's other fields stay area work."""
    from apps.accounts import rbac
    from apps.makerspaces.member_unit_scope import require_space_wide
    require_space_wide(actor, makerspace_id, rbac.Action.MANAGE_BOOKINGS)


@transaction.atomic
def create_space(
    *, makerspace, actor, name, kind, description, capacity, location, is_public,
    audit_service, show_public_availability=False,
    show_public_booker_names=False,
    approval_mode=None, custom_form=None,
    requester_notifications_enabled=None, payment_amount=0, machine_type=None, machine=None,
):
    locked_makerspace = lock_makerspace(makerspace.pk, role="write", no_key=True)
    from .booking_authority import require_tenant
    require_tenant(actor, locked_makerspace)
    if payment_amount:
        _require_price_authority(actor, locked_makerspace.pk)
    from apps.managed_hosting.extra_quotas import check_extra_quota
    check_extra_quota(locked_makerspace, "bookable_spaces")  # decision 284: typed 409
    machine = _machine(locked_makerspace, machine)
    machine_type = machine.machine_type if machine else _machine_type(locked_makerspace, machine_type)
    # Decision 343: a machine type's booking defaults seed a new space of that type (never a hard dependency:
    # only consulted when a type is set, which means the machines app is installed).
    type_defaults = _type_booking_defaults(locked_makerspace, machine_type)
    approval_mode = approval_mode or type_defaults.pop("approval_mode", None) or BookableSpace.ApprovalMode.INSTANT
    type_defaults.pop("approval_mode", None)
    space = BookableSpace(
        makerspace=locked_makerspace,
        created_by=actor,
        name=name,
        kind=kind,
        description=description,
        capacity=capacity,
        location=location,
        is_public=is_public,
        show_public_availability=show_public_availability,
        show_public_booker_names=show_public_booker_names,
        approval_mode=approval_mode,
        custom_form=_canonical_form(custom_form),
        requester_notifications_enabled=requester_notifications_enabled,
        payment_amount=payment_amount,
        machine_type=machine_type,
        machine=machine,
        is_active=True,
        **type_defaults,
    )
    _validate_public_visibility(space)
    _validate(space)
    space.save()
    _audit(space, actor, 'booking.space_created', space, audit_service)
    space.refresh_from_db()
    return space


@transaction.atomic
def update_space(space, *, actor, audit_service, expected_updated_at=None, **changes):
    parents = BookableSpace.objects.select_related("makerspace")
    locked = lock_domain_parent((space.makerspace_id,), parents, role="write", strength="update").get(pk=space.pk)
    from .booking_authority import require
    require(actor, locked, "edit_details")
    from .booking_permissions import DESCRIPTIVE_FIELDS
    from .booking_authority import can_manage_grants
    if not can_manage_grants(actor, locked) and set(changes) - DESCRIPTIVE_FIELDS:
        from rest_framework.exceptions import PermissionDenied
        raise PermissionDenied(gettext("Resource grants allow descriptive fields only."))
    if not locked.is_active:
        raise BookingInvalidTransition(gettext("Inactive spaces cannot be updated."), code="space_inactive")
    if "payment_amount" in changes and changes["payment_amount"] != locked.payment_amount:
        _require_price_authority(actor, locked.makerspace_id)
    if expected_updated_at is not None and expected_updated_at != locked.updated_at:
        raise SpaceStale()
    unknown = set(changes) - SPACE_FIELDS
    if unknown:
        raise serializers.ValidationError(
            {field: 'This field cannot be updated.' for field in sorted(unknown)}
        )
    if 'custom_form' in changes:
        changes['custom_form'] = _canonical_form(changes['custom_form'], stored=locked.custom_form)
    if 'machine_type' in changes:
        changes['machine_type'] = _machine_type(locked.makerspace, changes['machine_type'])
    if 'machine' in changes:
        changes['machine'] = _machine(locked.makerspace, changes['machine'], locked.pk)
        if changes['machine'] is not None:
            changes['machine_type'] = changes['machine'].machine_type
    if (getattr(settings, "BOOKING_REQUIRE_LINKED_MACHINE_TYPE", False) and locked.machine_id
            and 'machine' not in changes and 'machine_type' in changes
            and getattr(changes['machine_type'], 'pk', None) != locked.machine.machine_type_id):
        raise serializers.ValidationError({"machine_type": gettext("Use the linked machine's type.")})
    if any(field in changes and getattr(changes[field], 'pk', None) != getattr(locked, f'{field}_id')
           for field in ('machine', 'machine_type')):
        require_no_live_bookings(locked)  # decision 1124: bookings must not silently move machine
    for field, value in changes.items():
        setattr(locked, field, value)
    _validate_public_visibility(locked)
    _validate(locked)
    if changes:
        locked.save(update_fields=[*sorted(changes), 'updated_at'])
    _audit(
        locked,
        actor,
        'booking.space_updated',
        locked,
        audit_service,
        {'changed_fields': sorted(changes)},
    )
    if 'payment_amount' in changes:
        # Lane L24: a lowered room price opens refund cases for paid upcoming bookings.
        from apps.payments.price_drop.triggers import after_space_price
        after_space_price(actor, locked)
    locked.refresh_from_db()
    return locked


@transaction.atomic
def deactivate_space(space, *, actor, audit_service):
    parents = BookableSpace.objects.select_related("makerspace")
    locked = lock_domain_parent((space.makerspace_id,), parents, role="write", strength="update").get(pk=space.pk)
    from .booking_authority import require
    require(actor, locked, None)
    if not locked.is_active:
        raise BookingInvalidTransition(gettext("Space is already inactive."), code="space_already_inactive")
    require_no_live_bookings(locked)  # decision 1124
    locked.is_active = False
    locked.save(update_fields=['is_active', 'updated_at'])
    _audit(
        locked,
        actor,
        'booking.space_deactivated',
        locked,
        audit_service,
        {'old_status': 'active', 'new_status': 'inactive'},
    )
    locked.refresh_from_db()
    return locked


@transaction.atomic
def reactivate_space(space, *, actor, audit_service):
    from .booking_authority import require
    from .services_bookings import _locked_space
    from apps.managed_hosting.extra_quotas import check_extra_quota

    locked = _locked_space(space.pk)
    require(actor, locked, None)
    if locked.is_active:
        raise BookingInvalidTransition(gettext("Space is already active."), code="space_already_active")
    check_extra_quota(locked.makerspace, "bookable_spaces")
    _machine(locked.makerspace, locked.machine_id, locked.pk)
    locked.is_active = True
    locked.save(update_fields=["is_active", "updated_at"])
    _audit(locked, actor, "booking.space_reactivated", locked, audit_service,
           {"old_status": "inactive", "new_status": "active"})
    return locked
