from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import close_old_connections, connection, connections
from django.utils import timezone

from apps.accounts.models import User
from apps.bookings import service_payments as booking_payments
from apps.bookings import services_bookings
from apps.bookings.models import BookableSpace, Booking
from apps.events import service_payments as event_payments
from apps.events import services as event_services
from apps.events.models import Event, EventRegistration
from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.models import (
    MakerspaceMembership,
    MakerspaceRole,
)
from apps.payments.models import Payment
from tests.payments.test_models import configured_settings
from tests.payments.account_helpers import make_payer
from tests.return_helpers import make_member, make_space, make_user


pytestmark = pytest.mark.django_db


def enable_payments(makerspace, domain, *, currency="usd"):
    # The A6 master switch is an additive AND, so a per-domain feature alone is
    # no longer enough to charge.
    makerspace.enabled_features = ["payments.enabled", f"payments.{domain}", "charges.enabled", f"charges.{domain}"]
    makerspace.save(update_fields=["enabled_features", "updated_at"])
    settings = configured_settings(makerspace)
    settings.default_currency = currency
    settings.save(update_fields=["default_currency"])


def chargeable_space(makerspace, actor, *, mode="instant", amount="12.50"):
    return BookableSpace.objects.create(
        makerspace=makerspace,
        created_by=actor,
        name="Paid room",
        approval_mode=mode,
        payment_amount=amount,
    )


def with_phone(user):
    user.phone = "1"
    user.save(update_fields=["phone"])
    return user


def booking_times():
    start = timezone.now() + timedelta(days=1)
    return start, start + timedelta(hours=1)


def test_instant_and_approved_bookings_charge_without_checkout_blocking(
    monkeypatch,
    django_capture_on_commit_callbacks,
):
    makerspace = make_space("paid-bookings")
    actor = with_phone(make_payer("paid-booker", makerspace))
    enable_payments(makerspace, "bookings", currency="eur")
    monkeypatch.setattr(
        booking_payments,
        "create_checkout",
        lambda _payment: (_ for _ in ()).throw(RuntimeError("Stripe down")),
    )

    start, end = booking_times()
    with django_capture_on_commit_callbacks(execute=True):
        instant = services_bookings.create_booking(
            chargeable_space(makerspace, actor),
            starts_at=start,
            ends_at=end,
            member=actor,
            actor=actor,
        )
    assert instant.status == Booking.Status.CONFIRMED
    instant_payment = Payment.objects.get(subject_id=instant.pk)
    assert (instant_payment.amount, instant_payment.currency) == (12.50, "eur")

    pending = services_bookings.create_booking(
        chargeable_space(makerspace, actor, mode="approve"),
        starts_at=start + timedelta(hours=2),
        ends_at=end + timedelta(hours=2),
        member=actor,
        actor=actor,
    )
    assert pending.status == Booking.Status.PENDING
    assert not Payment.objects.filter(subject_id=pending.pk).exists()
    with django_capture_on_commit_callbacks(execute=True):
        approved = services_bookings.approve_booking(
            pending, actor=make_member("paid-bookings-manager", makerspace))
    assert approved.status == Booking.Status.CONFIRMED
    assert Payment.objects.filter(subject_id=pending.pk).count() == 1


def test_event_charges_registered_and_promoted_once(monkeypatch, django_capture_on_commit_callbacks):
    makerspace = make_space("paid-events")
    first = with_phone(make_payer("paid-event-first", makerspace))
    second = with_phone(make_payer("paid-event-second", makerspace))
    enable_payments(makerspace, "events")
    monkeypatch.setattr(event_payments, "create_checkout", lambda _payment: None)
    start = timezone.now() + timedelta(days=1)
    event = Event.objects.create(
        makerspace=makerspace,
        title="Paid event",
        starts_at=start,
        ends_at=start + timedelta(hours=2),
        capacity=1,
        is_public=True,
        status=Event.Status.PUBLISHED,
        payment_amount="7.00",
    )

    registered = event_services.register(event, member=first, actor=first)
    waitlisted = event_services.register(event, member=second, actor=second)
    assert registered.status == EventRegistration.Status.REGISTERED
    assert waitlisted.status == EventRegistration.Status.WAITLISTED
    assert Payment.objects.filter(subject_id=registered.pk).count() == 1
    assert not Payment.objects.filter(subject_id=waitlisted.pk).exists()

    # The member cancels their own place; staff cancellation needs manage_registrations.
    # Open charges are cancelled after commit, as are the promotion side effects.
    with django_capture_on_commit_callbacks(execute=True):
        event_services.cancel_registration(registered, actor=first, member_cancel=True)
    assert Payment.objects.get(subject_id=registered.pk).status == Payment.Status.CANCELED
    waitlisted.refresh_from_db()
    assert waitlisted.status == EventRegistration.Status.REGISTERED
    assert Payment.objects.filter(subject_id=waitlisted.pk).count() == 1


def test_legacy_membership_has_one_dues_charge_per_activation(monkeypatch):
    makerspace = make_space("paid-membership")
    manager = make_member("paid-membership-manager", makerspace)
    user = make_user("paid-membership-user", access_status=User.AccessStatus.ACTIVE)
    makerspace.membership_dues_amount = "20.00"
    makerspace.save(update_fields=["membership_dues_amount", "updated_at"])
    enable_payments(makerspace, "membership")
    role = MakerspaceRole.objects.filter(
        makerspace=makerspace,
        slug="member",
    ).order_by("id").first()
    monkeypatch.setattr(
        "apps.makerspaces.membership_payments.create_checkout",
        lambda _payment: None,
    )

    membership = _activate_membership(
        manager, makerspace, user, role, source="join"
    )
    charges = Payment.objects.filter(
        makerspace=makerspace, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
        subject_id=membership.pk,
    )
    payment = charges.get()
    assert payment.status == Payment.Status.PENDING
    membership.status = "revoked"
    membership.save(update_fields=["status"])
    reactivated = _activate_membership(
        manager, makerspace, user, role, source="join"
    )
    _activate_membership(manager, makerspace, user, role, source="approval")

    assert (reactivated.pk, reactivated.status) == (membership.pk, "active")
    assert charges.count() == 2
    payment.refresh_from_db()
    assert payment.status == Payment.Status.CANCELED
    fresh = charges.get(status=Payment.Status.PENDING)
    assert (fresh.member_id, fresh.amount, fresh.currency) == (user.pk, payment.amount, payment.currency)
    assert fresh.created_at >= reactivated.activated_at > payment.created_at


def test_zero_amount_and_membership_module_disable_charging(monkeypatch):
    """What still suppresses a charge entirely, and what only suppresses the RAIL.

    Rewritten with the charge-tracking split. A missing online feature or missing
    credentials no longer destroys the debt -- that was the bug: a cash-only space lost
    every charge. Those two cases now record a PENDING row with no checkout behind it.
    Only a zero amount (nothing is owed) and a missing domain module (the space does not
    run that domain at all) still mean no row exists.
    """
    monkeypatch.setattr(booking_payments, "create_checkout", lambda _payment: None)
    actor_and_spaces = []
    for suffix in ("zero", "feature", "credentials"):
        makerspace = make_space(f"payments-off-{suffix}")
        actor = with_phone(make_payer(f"payments-off-{suffix}-member", makerspace))
        actor_and_spaces.append((makerspace, actor))
    zero, feature_off, credentials_off = actor_and_spaces
    enable_payments(zero[0], "bookings")
    configured_settings(feature_off[0])
    credentials_off[0].enabled_features = ["payments.enabled", "payments.bookings", "charges.enabled", "charges.bookings"]
    credentials_off[0].save(update_fields=["enabled_features", "updated_at"])

    for makerspace, actor in actor_and_spaces:
        start, end = booking_times()
        booking = services_bookings.create_booking(
            chargeable_space(
                makerspace,
                actor,
                amount="0" if makerspace == zero[0] else "5",
            ),
            starts_at=start,
            ends_at=end,
            member=actor,
            actor=actor,
        )
        charge = Payment.objects.filter(subject_id=booking.pk).first()
        if makerspace == zero[0]:
            assert charge is None
            continue
        # The debt is on the books; only the rail is missing.
        assert charge is not None
        assert charge.status == Payment.Status.PENDING
        assert charge.checkout_url == ""
        assert charge.stripe_checkout_url == ""
    # Nothing resolved for the credentials-off space, so its row has no vendor at all.
    credentials_off_charge = Payment.objects.get(makerspace=credentials_off[0])
    assert credentials_off_charge.provider == Payment.Provider.UNCLAIMED

    membership_space = make_space("payments-off-membership-module")
    membership_actor = make_payer(
        "payments-off-membership-member",
        membership_space,
    )
    membership_space.membership_dues_amount = "9.00"
    enable_payments(membership_space, "membership")
    membership_space.enabled_modules = [
        module
        for module in membership_space.enabled_modules
        if module != "membership"
    ]
    membership_space.save(update_fields=["enabled_modules", "updated_at"])
    membership = MakerspaceMembership.objects.get(
        makerspace=membership_space,
        user=membership_actor,
    )
    from apps.makerspaces.membership_payments import create_for_active_membership

    assert create_for_active_membership(membership, membership_actor) is None


@pytest.mark.django_db(transaction=True)
def test_concurrent_booking_helper_is_idempotent(monkeypatch):
    makerspace = make_space("payment-concurrent-booking")
    actor = make_payer("payment-concurrent-member", makerspace)
    enable_payments(makerspace, "bookings")
    booking = Booking.objects.create(
        space=chargeable_space(makerspace, actor, amount="4.00"),
        member=actor,
        name=actor.username,
        email=actor.email,
        phone="1",
        starts_at=booking_times()[0],
        ends_at=booking_times()[1],
    )
    monkeypatch.setattr(booking_payments, "create_checkout", lambda _payment: None)

    def create():
        close_old_connections()
        try:
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
            row = Booking.objects.select_related("space__makerspace", "member").get(
                pk=booking.pk
            )
            result = booking_payments.create_for_confirmed_booking(row, actor)
            return result.pk if result else None
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _index: create(), range(2), timeout=30))
    assert Payment.objects.filter(
        subject_type=Payment.SubjectType.BOOKING,
        subject_id=booking.pk,
    ).count() == 1


def test_new_payment_subjects_require_same_tenant_and_membership_user():
    makerspace = make_space("payment-subject-validation")
    other = make_space("payment-subject-validation-other")
    actor = make_payer("payment-subject-validation-member", makerspace)
    outsider = make_payer("payment-subject-validation-outsider", other)
    now = timezone.now() + timedelta(days=1)
    booking = Booking.objects.create(
        space=chargeable_space(makerspace, actor),
        member=actor,
        name=actor.username,
        email=actor.email,
        phone="1",
        starts_at=now,
        ends_at=now + timedelta(hours=1),
    )
    membership = MakerspaceMembership.objects.get(
        makerspace=makerspace,
        user=actor,
    )

    with pytest.raises(ValidationError):
        Payment.objects.create(
            makerspace=other,
            subject_type=Payment.SubjectType.BOOKING,
            subject_id=booking.pk,
            member=actor,
            amount="1.00",
            currency="usd",
            created_by=actor,
        )
    with pytest.raises(ValidationError):
        Payment.objects.create(
            makerspace=makerspace,
            subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
            subject_id=membership.pk,
            member=outsider,
            amount="1.00",
            currency="usd",
            created_by=actor,
        )
