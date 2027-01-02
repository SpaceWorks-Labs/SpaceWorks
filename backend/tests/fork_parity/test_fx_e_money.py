"""Fork parity for registration, release recovery, refund balances, and reporting."""

from datetime import timedelta
from decimal import Decimal
from unittest.mock import Mock

import pytest
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.bookings import service_payments as booking_payments
from apps.bookings import services as booking_services
from apps.bookings.models import BookableSpace
from apps.events import service_payments as event_payments
from apps.events import services as event_services
from apps.events.models import EventRegistration
from apps.machines.models import Machine, MachineType
from apps.maintenance.ledger import post_machine_log
from apps.maintenance.models import MaintenanceLog
from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.membership_revocation import revoke_membership
from apps.makerspaces.models import MakerspaceRole
from apps.payments import stripe_client
from apps.payments.checkout_coordination import create_checkout_url
from apps.payments.checkout_subject import PaymentSubjectCancelled
from apps.payments.models import Payment, PaymentCaptureFlag, RefundCase
from apps.payments.reconciliation import mark_offline
from apps.payments.refund_case_sweeper import rebuild_missed_refund_cases
from apps.payments.refund_policy import refundable_balance
from apps.payments.services_mobile import create_mobile_intent
from apps.payments.services_refunds_offline import record_offline_refund
from apps.payments.services_webhooks import apply_webhook_event
from tests.events.collab_helpers import client_for, make_member, make_space, make_staff
from tests.events.test_registration_cancel_api import cancel_url, enable_charges, register
from tests.fixed_roles.helpers import assign_builtin_roles
from tests.operations.test_org_report_api import _grant, _organization, _own, _url
from tests.payments.refund_case_helpers import charge, paid_event, policy, receipt, space_with_currency
from tests.payments.test_mobile_payments import device_client
from tests.payments.test_models import configured_settings
from tests.payments.test_refund_case_decisions import approve
from tests.payments.test_refunds import FakeStripe, refund_url, stripe_space
from tests.return_helpers import enable_online_rail, make_user, settlement_details

pytestmark = pytest.mark.django_db


def _assert_response(response, status, code=None):
    assert (response.status_code, response.data.get("code")) == (status, code), response.data


def _event_payment(registration):
    return Payment.objects.get(subject_type=Payment.SubjectType.EVENT_REGISTRATION, subject_id=registration.pk)


@pytest.mark.parametrize("by_staff", [False, True])
@pytest.mark.parametrize("already_paid", [False, True])
def test_cancelled_paid_event_registrations_get_a_new_charge(
    by_staff, already_paid, django_capture_on_commit_callbacks,
):
    space = make_space("fx-e-register")
    member, staff = make_member(space), make_staff(space)
    enable_charges(space)
    policy(space, full=0, partial=0)
    event = paid_event(space)
    first = register(event, member)
    previous = _event_payment(first)
    if already_paid:
        mark_offline(previous, staff, settlement=settlement_details())
    with django_capture_on_commit_callbacks(execute=True):
        _assert_response(client_for(member).post(cancel_url(space, first), {}, format="json"), 200)

    staff_url = reverse("admin-event-registration-list", args=[event.pk])
    if by_staff:
        response = client_for(staff).post(staff_url, {"member_id": member.pk}, format="json")
        _assert_response(response, 201)
        new_id = response.data["id"]
    else:
        url = reverse("public-event-register", kwargs={"makerspace_slug": space.slug, "public_token": event.public_token})
        response = client_for(member).post(url, {"custom_answers": {}}, format="json")
        _assert_response(response, 201)
        new_id = response.data["registration_id"]

    assert new_id != first.pk
    first.refresh_from_db()
    previous.refresh_from_db()
    assert first.status == EventRegistration.Status.CANCELLED
    assert previous.status == (Payment.Status.PAID_OFFLINE if already_paid else Payment.Status.CANCELED)
    assert list(previous.refund_cases.values_list("status", "due_amount")) == (
        [(RefundCase.Status.OPEN, previous.amount)] if already_paid else []
    )
    new = EventRegistration.objects.get(pk=new_id)
    assert (new.status, new.member_id) == (EventRegistration.Status.REGISTERED, member.pk)
    fresh_charge = _event_payment(new)
    assert (fresh_charge.status, fresh_charge.amount, fresh_charge.currency) == (
        Payment.Status.PENDING, previous.amount, previous.currency,
    )
    _assert_response(client_for(staff).post(staff_url, {"member_id": member.pk}, format="json"),
                     409, "duplicate_registration")
    assert event.registrations.count() == 2


def _cannot_release(**kwargs):
    raise RuntimeError("Payment release unavailable")


@pytest.mark.parametrize("subject", ["event", "registration"])
@pytest.mark.parametrize("rail", ["checkout", "native"])
def test_cancelled_pending_event_charge_refuses_checkout_and_native(
    monkeypatch, django_capture_on_commit_callbacks, subject, rail,
):
    space = make_space("fx-e-cancelled-checkout")
    enable_online_rail(space, "events")
    credentials = configured_settings(space)
    credentials.stripe_publishable_key = "pk_test_fx_e"
    credentials.save(update_fields=["stripe_publishable_key"])
    member, staff = make_member(space), make_staff(space)
    monkeypatch.setattr(event_payments, "create_checkout", Mock())
    event = paid_event(space)
    registration = register(event, member)
    payment = _event_payment(registration)
    if rail == "checkout":
        Payment.objects.filter(pk=payment.pk).update(checkout_url="https://checkout.stripe.com/fx-e-stale")

    monkeypatch.setattr(event_payments, "cancel_pending", _cannot_release)
    with django_capture_on_commit_callbacks(execute=True):
        if subject == "event":
            assert event_services.cancel(event, actor=staff).status == "cancelled"
        else:
            assert event_services.cancel_registration(registration, actor=member, member_cancel=True).status == "cancelled"
    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING

    checkout_provider = Mock(return_value={"id": "cs_fx_e", "url": "https://checkout.stripe.com/fx-e"})
    native_provider = Mock(return_value={"id": "pi_fx_e", "client_secret": "pi_fx_e_secret"})
    monkeypatch.setattr(stripe_client, "create_checkout_session", checkout_provider)
    monkeypatch.setattr(stripe_client, "create_payment_intent", native_provider)
    if rail == "checkout":
        client, url = client_for(member), reverse("member-payment-checkout", args=[space.pk, payment.pk])
        create = create_checkout_url
    else:
        client = device_client(member, space)
        url = reverse("member-payment-mobile-intent", args=[space.pk, payment.pk])
        create = create_mobile_intent
    _assert_response(client.post(url, {}, format="json"), 409, "payment_subject_cancelled")
    with pytest.raises(PaymentSubjectCancelled) as error:
        create(payment.pk, actor=member)
    assert (error.value.status_code, error.value.detail["code"]) == (409, "payment_subject_cancelled")
    checkout_provider.assert_not_called()
    native_provider.assert_not_called()


@pytest.mark.parametrize("subject", ["event_registration", "booking"])
def test_pending_release_failure_audits_original_terms_and_sweeps_once(
    monkeypatch, django_capture_on_commit_callbacks, subject,
):
    space = make_space("fx-e-release-retry")
    member = make_member(space)
    with monkeypatch.context() as patch:
        with django_capture_on_commit_callbacks(execute=True):
            if subject == "event_registration":
                enable_charges(space)
                target = register(paid_event(space), member)
                payment = _event_payment(target)
                patch.setattr(event_payments, "cancel_pending", _cannot_release)
                cancelled = event_services.cancel_registration(target, actor=member, member_cancel=True)
            else:
                room = BookableSpace.objects.create(makerspace=space, name="Bench", approval_mode="instant")
                start = timezone.now() + timedelta(days=1)
                target = booking_services.create_booking(room, starts_at=start, ends_at=start + timedelta(hours=1),
                                                         member=member)
                payment = charge(space, member, subject_type=subject, subject_id=target.pk,
                                 status=Payment.Status.PENDING)
                patch.setattr(booking_payments, "cancel_or_hold", _cannot_release)
                # Decision 2383: releasing is a database write only, so place and charge are cancelled together or not at all.
                with pytest.raises(RuntimeError):
                    booking_services.cancel_booking(target, actor=member, member_cancel=True)

    payment.refresh_from_db()
    assert payment.status == Payment.Status.PENDING
    if subject == "booking":
        target.refresh_from_db()
        assert target.status != "cancelled"
        assert not AuditLog.objects.filter(makerspace=space, action="payment.release_failed").exists()
        return
    assert cancelled.status == "cancelled"
    failed = AuditLog.objects.get(makerspace=space, action="payment.release_failed")
    assert failed.actor_id == member.pk
    assert failed.meta == {
        "payment_id": payment.pk, "subject_id": target.pk, "subject_type": subject,
        "amount": str(payment.amount), "currency": payment.currency,
    }
    assert rebuild_missed_refund_cases(makerspace_id=space.pk)["released"] == 1
    assert rebuild_missed_refund_cases(makerspace_id=space.pk)["released"] == 0
    payment.refresh_from_db()
    assert payment.status == Payment.Status.CANCELED
    assert AuditLog.objects.filter(makerspace=space, action="payment.canceled", target_id=str(payment.pk)).count() == 1


def _apply_capture(payment, capture_id, minor):
    apply_webhook_event(payment.makerspace, {
        "id": f"evt_{capture_id}", "type": "checkout.session.completed",
        "data": {"object": {
            "id": payment.stripe_checkout_session_id, "payment_status": "paid", "payment_intent": capture_id,
            "currency": payment.currency, "amount_total": minor,
        }},
    })
    return PaymentCaptureFlag.objects.get(payment=payment, provider_payment_id=capture_id)


def _resolve_capture(staff, flag):
    response = client_for(staff).post(reverse("capture-flag-resolve", args=[flag.makerspace_id, flag.pk]),
                                      {"resolution": "refund_case"}, format="json")
    _assert_response(response, 200)
    return RefundCase.objects.get(pk=response.data["refund_case"])


@pytest.mark.parametrize("regular_first", [True, False])
def test_duplicate_capture_and_regular_full_refund_have_independent_balances(
    regular_first, monkeypatch, django_capture_on_commit_callbacks,
):
    space, staff = stripe_space("fx-e-duplicate-capture", monkeypatch, [{"id": "re_extra", "status": "pending"}])
    payment = _capture_ready_charge(space, monkeypatch)
    # The stale link survives the offline settlement.
    payment = mark_offline(payment, staff, settlement=settlement_details())
    registration = EventRegistration.objects.get(pk=payment.subject_id)
    with django_capture_on_commit_callbacks(execute=True):
        event_services.cancel(registration.event, actor=staff)
    regular = RefundCase.objects.get(payment=payment)
    if regular_first:
        record_offline_refund(payment, amount=payment.amount, reason="Desk refund", receipt=receipt(), actor=staff)
    flag = _apply_capture(payment, "pi_extra", 2750)
    assert flag.kind == PaymentCaptureFlag.Kind.DUPLICATE
    case = _resolve_capture(staff, flag)
    assert case.due_amount == Decimal("27.50")
    before = refundable_balance(payment)
    _assert_response(approve(staff, case, {"amount": "27.51"}), 409, "refund_exceeds_balance")
    with django_capture_on_commit_callbacks(execute=True):
        _assert_response(approve(staff, case, {}), 200)
    case.refresh_from_db()
    assert (case.refund.status, case.refund.amount) == ("pending", Decimal("27.50"))
    apply_webhook_event(space, {
        "id": "evt_extra_refunded", "type": "refund.updated",
        "data": {"object": {"id": "re_extra", "payment_intent": "pi_extra", "amount": 2750, "status": "succeeded"}},
    })
    case.refund.refresh_from_db()
    assert case.refund.status == "succeeded"
    assert FakeStripe.calls[0][0]["payment_intent"] == "pi_extra"
    assert refundable_balance(payment) == before
    if not regular_first:
        regular.refresh_from_db()
        assert regular.status == RefundCase.Status.OPEN
        record_offline_refund(payment, amount=payment.amount, reason="Desk refund", receipt=receipt(), actor=staff)
    assert refundable_balance(payment) == 0


def _capture_ready_charge(space, monkeypatch):
    enable_online_rail(space, "events")
    space.enabled_features = [*space.enabled_features, "billing.capture_flags"]
    space.save(update_fields=["enabled_features"])
    monkeypatch.setattr(event_payments, "create_checkout", Mock())
    monkeypatch.setattr(stripe_client, "expire_checkout_session", Mock(return_value=False))
    registration = register(paid_event(space), make_member(space))
    payment = _event_payment(registration)
    Payment.objects.filter(pk=payment.pk).update(stripe_checkout_session_id=f"cs_{payment.pk}")
    payment.refresh_from_db()
    assert payment.provider == Payment.Provider.STRIPE
    return payment


def test_late_capture_refund_uses_captured_amount_and_blocks_regular_refund(
    monkeypatch, django_capture_on_commit_callbacks,
):
    space, staff = stripe_space("fx-e-late-capture", monkeypatch, [{"id": "re_late", "status": "succeeded"}])
    payment = _capture_ready_charge(space, monkeypatch)
    monkeypatch.setattr(stripe_client, "expire_checkout_session", Mock(return_value=True))
    registration = EventRegistration.objects.get(pk=payment.subject_id)
    with django_capture_on_commit_callbacks(execute=True):
        event_services.cancel(registration.event, actor=staff)
    payment.refresh_from_db()
    assert payment.status == Payment.Status.CANCELED
    flag = _apply_capture(payment, "pi_late", 3175)
    assert flag.kind == PaymentCaptureFlag.Kind.LATE
    case = _resolve_capture(staff, flag)
    assert case.due_amount == Decimal("31.75")
    direct = client_for(staff).post(refund_url(payment), {"amount": "20.00", "reason": "Regular refund"}, format="json")
    _assert_response(direct, 400, "refund_exceeds_balance")
    with django_capture_on_commit_callbacks(execute=True):
        _assert_response(approve(staff, case, {}), 200)
    assert FakeStripe.calls[0][0]["payment_intent"] == "pi_late"
    case.refresh_from_db()
    assert (case.refund.status, case.refund.amount) == ("succeeded", Decimal("31.75"))


def _maintenance_log(space, actor, *, cost, currency="", ledger_currency=None):
    kind, _ = MachineType.objects.get_or_create(makerspace=space, slug="laser", defaults={"name": "Laser"})
    machine, _ = Machine.objects.get_or_create(makerspace=space, machine_type=kind, name="Laser cutter")
    row = MaintenanceLog.objects.create(
        machine=machine, performed_by=actor, summary="Replaced belts", cost=Decimal(cost), cost_currency=currency,
    )
    if ledger_currency:
        post_machine_log(actor, row, currency=ledger_currency)
    return row


@pytest.fixture
def maintenance_spaces():
    first, second = space_with_currency("fx-e-maintenance", "usd"), space_with_currency("fx-e-maintenance-org", "inr")
    actor = make_staff(first)
    organization = _organization("fx-e-maintenance-org")
    _own(organization, first, second)
    _grant(organization, actor, rbac.Action.MANAGE_MACHINES)
    assert _maintenance_log(first, actor, cost="12.50", ledger_currency="inr").cost_currency == "usd"
    _maintenance_log(first, actor, cost="7.25", currency="usd")
    other_actor = make_staff(second)
    assert _maintenance_log(second, other_actor, cost="2.50").cost_currency == "inr"
    return first, second, organization, actor


def test_maintenance_activity_totals_are_partitioned_by_currency(maintenance_spaces):
    space, second, organization, actor = maintenance_spaces
    client = client_for(actor)

    def amounts(rows):
        return sorted((row["currency"], Decimal(str(row["total_cost"]))) for row in rows if row["period"])

    response = client.get(reverse("analytics-maintenance-activity", args=[space.pk]))
    _assert_response(response, 200)
    assert amounts(response.data["typed_rows"]) == [("inr", Decimal("12.50")), ("usd", Decimal("7.25"))]
    url = _url(organization, "maintenance-activity")
    _assert_response(client.get(url), 403, "permission_denied")
    laser = MachineType.objects.get(makerspace=second, slug="laser")
    assign_builtin_roles(actor, second, "machine_manager", machine_types=[laser])
    actor.refresh_from_db()
    combined = client_for(actor).get(url)
    _assert_response(combined, 200)
    assert amounts(combined.data["total"]["rows"]) == [
        ("inr", Decimal("2.50")), ("inr", Decimal("12.50")), ("usd", Decimal("7.25")),
    ]


def test_fablab_health_keeps_currency_totals_separate_in_space_and_organization(maintenance_spaces):
    space, _, organization, actor = maintenance_spaces
    client = client_for(actor)
    response = client.get(reverse("analytics-fablab-health", args=[space.pk]))
    _assert_response(response, 200)
    row = response.data["typed_rows"][0]
    assert (row["maintenance_logs"], row["maintenance_total_cost"]) == (2, "INR 12.50, USD 7.25")
    combined = client.get(_url(organization, "fablab-health"))
    _assert_response(combined, 200)
    total = combined.data["total"]["rows"][0]
    assert (total["maintenance_logs"], total["maintenance_total_cost"]) == (3, "INR 15.00, USD 7.25")


@pytest.mark.parametrize("already_paid", [False, True])
def test_rejoining_raises_fresh_dues_and_never_duplicates_an_activation(already_paid):
    space = make_space("fx-e-dues")
    space.membership_dues_amount = Decimal("20")
    space.enabled_features = ["charges.enabled", "charges.membership"]
    space.save(update_fields=["membership_dues_amount", "enabled_features"])
    staff, user = make_staff(space), make_user("fx-e-dues-member", access_status="active")
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    membership = _activate_membership(staff, space, user, role, source="join")
    charges = Payment.objects.filter(makerspace=space, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
                                     subject_id=membership.pk)
    previous = charges.get()
    if already_paid:
        mark_offline(previous, staff, settlement=settlement_details())
    assert revoke_membership(staff, membership).status == "revoked"
    rejoined = _activate_membership(staff, space, user, role, source="join")
    _activate_membership(staff, space, user, role, source="join")

    assert (rejoined.pk, rejoined.status) == (membership.pk, "active")
    previous.refresh_from_db()
    fresh = charges.get(status=Payment.Status.PENDING)
    assert fresh.pk != previous.pk and fresh.provider == Payment.Provider.UNCLAIMED
    assert previous.status == (Payment.Status.PAID_OFFLINE if already_paid else Payment.Status.CANCELED)
    assert charges.count() == 2
    with pytest.raises(IntegrityError) as error, transaction.atomic():
        Payment.objects.bulk_create([Payment(
            makerspace=space, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP, subject_id=membership.pk,
            member=user, amount=fresh.amount, currency=fresh.currency, created_by=staff, provider=fresh.provider,
        )])
    assert error.value.__cause__.diag.constraint_name == "payment_one_pending_dues"
