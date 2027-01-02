"""CX9 C5 cell 261 (platform): existing debt vs new charges in every paused/read-only space, per charge domain.

Matrix (drift-guarded): every ``payments.availability.CHARGE_DOMAINS`` domain x space-control state
(new-charge refusal; the debt half uses a real membership-dues charge, the guard is domain-agnostic)
{read_only, suspended (= paused)}, through the real creators. The shared guard has
its own separate unit proof; no test-added write boundary may hide a missing join:
* a NEW charge raised by a user write is refused with the typed code (space_read_only /
  space_suspended) and no row;
* an EXISTING debt settles online through the settlement permit (gateway poll / provider webhook
  context): pending -> paid_online with exactly one ``payment.paid_online`` audit and its receipt;
* an offline settlement recorded by staff is a user write: decided refused in both states
  (decision #185 "read-only blocks every user's writes"; "paused spaces refuse all writes except
  settlement and the controls"); the live superadmin's audited bypass is the recording path (cited).
Managed-hosting operator billing (free / recorded / online) is cited.
"""
import sys
from datetime import timedelta
from decimal import Decimal
from importlib import import_module

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.availability import CHARGE_DOMAINS, SUBJECT_DOMAINS
from apps.payments.models import Payment
from apps.space_controls.errors import SpaceReadOnly, SpaceSuspended
from apps.space_controls.models import SpaceControlState
from apps.space_controls.write_policy import enforcing_read_only, fanout_context
from apps.tenant_migration.gate_runtime import tenant_write
from tests.census.cited_proofs_cx9_recon import assert_cited
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.assertions_census_D07 import rollback_block

pytestmark = [pytest.mark.django_db, pytest.mark.area_platform, pytest.mark.area_payments_ledger]
STATES = {"read_only": (SpaceReadOnly, "space_read_only"), "suspended": (SpaceSuspended, "space_suspended")}
CITED = (
    ("tests/space_controls/test_cross_audit_write_policy_cx9_wp6.py::test_live_superadmin_creates_exact_product_once_and_lift_restores_staff", ()),
    ("tests/space_controls/test_cross_audit_write_policy_cx9_wp6.py::test_revoked_root_is_rechecked_and_settlement_keeps_its_narrow_permit", ()),
    ("tests/space_controls/test_cross_audit_gate_interconnections_cx9_wp6.py::test_fanout_permits_are_narrow_and_restore_after_exit", ()),
    ("tests/r2_superadmin_local/test_managed_hosting.py::test_recorded_billing_and_enforcement_only_when_enabled", ()),
    ("tests/r2_superadmin_local/test_managed_hosting.py::test_online_checkout_with_mocks", ()),
    ("tests/r2_superadmin_local/test_managed_hosting.py::test_switch_off_changes_nothing_visible_or_enforced", ()),
)


def _subject(domain):
    return next(subject for subject, owner in sorted(SUBJECT_DOMAINS.items()) if owner == domain)


def test_every_charge_domain_has_a_subject_and_rules_are_cited():
    assert set(CHARGE_DOMAINS) == {"loans", "machines", "bookings", "events", "membership", "shop", "donations"}
    assert {domain: _subject(domain) for domain in CHARGE_DOMAINS}
    for citation, oracles in CITED:
        assert_cited(citation, *oracles)


def _apply(space, state):
    if state == "read_only":
        SpaceControlState.objects.create(makerspace=space, read_only_at=timezone.now(),
                                         read_only_source=SpaceControlState.ReadOnlySource.MANUAL)
    else:
        type(space).objects.filter(pk=space.pk).update(lifecycle_state="suspended")


@pytest.mark.parametrize("state", sorted(STATES))
def test_the_shared_write_boundary_refuses_before_its_body_without_effects(state):
    from tests.return_helpers import make_space
    space = make_space("recon-unit-guard-" + state.replace("_", "-"))
    error_type, code = STATES[state]
    _apply(space, state)
    before, reached = effects(), []
    with pytest.raises(error_type) as failure, enforcing_read_only(), tenant_write(space.pk):
        reached.append(True)
    assert (type(failure.value), failure.value.code) == (error_type, code)
    assert reached == []
    unchanged(before)


def _creator(domain, slug):
    """Real domain charge seams, with a priced persisted subject before admission."""
    from apps.payments.models import MakerspacePaymentSettings
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.payments.account_helpers import make_payer
    from tests.return_helpers import make_member
    space = live_space(slug, set(MODULE_KEYS) - {"payments"})
    space.enabled_features = sorted((set(space.enabled_features) | {"charges.enabled", f"charges.{domain}",
        "finance.donations"}) - {"events.deposits", "charges.pricing", "charges.discounts"})
    space.save(update_fields=["enabled_features"])
    actor, payer = make_member(slug + "-staff", space), make_payer(slug + "-payer", space)
    policy = MakerspacePaymentSettings.for_makerspace(space)
    policy.default_currency = "usd"
    policy.save()
    now = timezone.now()
    if domain == "loans":
        from apps.hardware_requests.models import HardwareRequest
        from apps.hardware_requests.loan_charges_issue import raise_deposit
        policy.loan_deposit_mode, policy.loan_deposit_amount = "fixed", Decimal("3")
        policy.save()
        row = HardwareRequest.objects.create(makerspace=space, requester=payer, requester_username=payer.username,
                                              status="issued")
        call = lambda: raise_deposit(row.pk, actor)
    elif domain == "machines":
        from apps.machines.models import MakerspaceMachineTypePricing
        from apps.machines.service_payments import create_for_completed_request
        from tests.payments.test_machine_payments import service_request
        row = service_request(space, actor, config={"metering_unit": "minutes", "requires_booking": False})
        MakerspaceMachineTypePricing.objects.create(makerspace=space, machine_type=row.assigned_machine.machine_type,
                                                    flat_fee="3", payment_enabled=True)
        call = lambda: create_for_completed_request(row, actor)
    elif domain == "bookings":
        from apps.bookings.models import Booking
        from apps.bookings.services_bookings import create_booking
        from apps.bookings.service_payments import create_for_confirmed_booking
        from tests.payments.test_track3_booking_event_charging import bookable
        # Admit the booking through its real workflow while free; then configure
        # its first charge. No debt or frozen approval quote exists beforehand.
        room = bookable(space, amount="0")
        row = create_booking(room, member=payer, starts_at=now + timedelta(hours=2),
                             ends_at=now + timedelta(hours=3), actor=payer)
        assert row.status == Booking.Status.CONFIRMED
        assert not Payment.objects.filter(subject_type="booking", subject_id=row.pk).exists()
        room.payment_amount = Decimal("3")
        room.save(update_fields=["payment_amount"])
        call = lambda: create_for_confirmed_booking(row, actor)
    elif domain == "events":
        from apps.events.service_payments import create_for_registered_registration
        from tests.events.checkin_helpers import make_event, register
        row = register(make_event(space, payment_amount=Decimal("3")), payer)
        call = lambda: create_for_registered_registration(row, actor)
    elif domain == "membership":
        from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
        from apps.makerspaces.membership_term_charges import raise_term_start
        plan = MembershipPlan.objects.create(makerspace=space, name="Paid term", interval="monthly", amount="3")
        membership = MakerspaceMembership.objects.get(makerspace=space, user=payer)
        row = MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now,
            ends_at=now + timedelta(days=30), price=Decimal("3"), currency="usd", created_by=actor)
        call = lambda: raise_term_start(actor, row)
    elif domain == "shop":
        from apps.shop.models import ShopOrder
        from apps.shop.orders_core import create_order, raise_charge
        from apps.shop.pricing import priced_basket
        from tests.shop.helpers import product
        _product, variant = product(space, actor, price="3", stock=1)
        basket = priced_basket(space, [{"variant_id": variant.pk, "quantity": 1}], person=payer, public=False)
        row = create_order(space, basket, channel=ShopOrder.Channel.POS, status=ShopOrder.Status.AWAITING_PAYMENT,
                           actor=actor, buyer=payer)
        call = lambda: raise_charge(row, basket, actor=actor)
    elif domain == "donations":
        from apps.payments.donations.identity import Donor
        from apps.payments.donations.services import create_gift
        donor = Donor(payer, payer.username, payer.email, payer)
        call = lambda: create_gift(space, donor, amount=Decimal("3"), actor=actor)[1]
    else:
        raise AssertionError(("Unclassified charge domain", domain))
    return space, call


# Raised after the work itself is saved, so their failure never undoes it: the refusal is logged, not passed on.
# A finished job leaves one audit row, or nobody would know that its charge is missing.
SWALLOWED = {"loans": [], "machines": ["machine_service_request.charge_failed"]}
# Where each of them logs what it swallowed: any other error would leave no charge too, so the refusal is read there.
LOGGED = {"loans": ("apps.hardware_requests.loan_charges_issue", "loan_charge_failed"),
          "machines": ("apps.machines.service_payments", "machine_service_charge_not_recorded")}


def _record_swallowed(monkeypatch, domain):
    module, message = LOGGED[domain]
    seen = []
    monkeypatch.setattr(import_module(module).logger, "exception",
                        lambda text, *args, **kwargs: seen.append((text, sys.exc_info()[1])))
    return seen, message


@pytest.mark.parametrize("state", sorted(STATES))
@pytest.mark.parametrize("domain", CHARGE_DOMAINS)
def test_a_new_charge_in_every_domain_is_refused_with_the_typed_code_and_no_row(domain, state, monkeypatch):
    from django.db import transaction
    error_type, code = STATES[state]
    space, create = _creator(domain, f"recon-new-{domain}-{state}".replace("_", "-"))
    with rollback_block(), enforcing_read_only():
        payment = create()
        assert isinstance(payment, Payment)
        assert (payment.status, payment.provider, payment.amount) == ("pending", "unclaimed", Decimal("3"))
        assert SUBJECT_DOMAINS[payment.subject_type] == domain
        assert Payment.objects.filter(pk=payment.pk).exists()
        transaction.set_rollback(True)
    _apply(space, state)
    before = effects()
    prior_payments, prior_audits = Payment.objects.count(), set(AuditLog.objects.values_list("pk", flat=True))
    with enforcing_read_only():
        if domain in SWALLOWED:
            seen, message = _record_swallowed(monkeypatch, domain)
            assert create() is None
            assert [(text, type(error), getattr(error, "code", None)) for text, error in seen] == [
                (message, error_type, code)]
        else:
            with pytest.raises(error_type) as refused:
                create()
            assert (type(refused.value), refused.value.code) == (error_type, code)
    assert Payment.objects.count() == prior_payments
    traces = AuditLog.objects.exclude(pk__in=prior_audits)
    assert list(traces.values_list("action", flat=True)) == SWALLOWED.get(domain, [])
    if not traces:
        unchanged(before)


@pytest.mark.parametrize("state", sorted(STATES))
def test_an_existing_debt_settles_online_while_a_staff_offline_record_is_a_refused_user_write(state):
    from apps.payments.online_settlement import settle_capture
    from tests.payments.test_manual_settlement_ledger import _dues
    from tests.payments.account_helpers import make_payer
    from tests.return_helpers import authenticated_client, make_member, make_space, settlement_payload
    error_type, code = STATES[state]
    space = make_space(f"recon-debt-{state}".replace("_", "-"))
    staff = make_member(f"recon-debt-staff-{state}"[:30], space)
    debt = _dues(space, make_payer(f"recon-debt-payer-{state}"[:30], space))
    client = authenticated_client(staff)
    path = f"/api/v1/admin/makerspace/{space.pk}/payments/{debt.pk}/mark-offline"
    from django.db import transaction
    with rollback_block():
        baseline = client.post(path, settlement_payload(), format="json")
        assert (baseline.status_code, baseline.data.get("code")) == (200, None)
        assert Payment.objects.get(pk=debt.pk).status == "paid_offline"
        transaction.set_rollback(True)
    _apply(space, state)
    before = effects()
    with enforcing_read_only():
        refused = client.post(path, settlement_payload(), format="json")
    assert (refused.status_code, refused.json().get("code")) == (423, code)
    unchanged(before)
    debt.refresh_from_db()
    assert debt.status == Payment.Status.PENDING
    with fanout_context("gateway_poll"), enforcing_read_only(), tenant_write(space.pk):
        settle_capture(Payment.objects.select_for_update().get(pk=debt.pk), provider=Payment.Provider.RAZORPAY,
                       capture_id=f"pay_recon_{state}", event_id=f"evt_recon_{state}", polled=True)
    debt.refresh_from_db()
    assert debt.status == Payment.Status.PAID_ONLINE
    assert AuditLog.objects.filter(action="payment.paid_online", target_id=str(debt.pk)).count() == 1
