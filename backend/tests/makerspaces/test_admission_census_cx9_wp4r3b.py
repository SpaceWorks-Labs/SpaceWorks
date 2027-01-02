"""Census from the admission choice registries, including free/offline charge gates."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces import membership_services
from apps.makerspaces.capabilities import FEATURES
from apps.makerspaces.membership_admission_payments import resume_after_payment
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.membership_vouching import vouch_for_request
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest, MembershipTerm
from apps.makerspaces.models_membership_rules import JoinMode, PaymentTiming
from apps.payments.models import ManualSettlement, Payment
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_admission_matrix import _setup, _voucher
from tests.makerspaces.test_membership_j1 import member_role
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.return_helpers import settlement_details

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]
BEHAVIOR = {"open": "activate", "approval": "review", "invite_only": "invite",
            "vouch": "vouch", "closed": "refuse"}
CHARGE_KEYS = tuple(sorted(key for key in FEATURES if key in {"charges.enabled", "charges.membership"}))


def snapshot():
    return tuple(list(model.objects.order_by("pk").values()) for model in (
        MembershipRequest, MakerspaceMembership, MembershipTerm, Payment, ManualSettlement, AuditLog))


def test_admission_choices_have_no_unreviewed_policy_or_timing():
    assert set(BEHAVIOR) == set(JoinMode.values)
    assert set(PaymentTiming.values) == {"before_activation", "after_activation"}
    assert set(CHARGE_KEYS) == {"charges.enabled", "charges.membership"}


@pytest.mark.parametrize("mode", JoinMode.values)
@pytest.mark.parametrize("timing", PaymentTiming.values)
@pytest.mark.parametrize("money", ("priced", "free", *CHARGE_KEYS))
def test_each_admission_policy_timing_and_charge_switch_records_exactly_one_debt(
        mode, timing, money, django_capture_on_commit_callbacks):
    space, actor, applicant, plan, _ = _setup(mode, paid=money != "free", timing=timing)
    # Offline is a complete ledger operation; no provider credentials or network are needed.
    space.enabled_modules = [key for key in space.enabled_modules if key != "payments"]
    if money in CHARGE_KEYS:
        space.enabled_features = [key for key in space.enabled_features if key != money]
    space.save(update_fields=["enabled_modules", "enabled_features"])
    before = snapshot()
    if BEHAVIOR[mode] in {"refuse", "invite"}:
        with no_domain_writes(), pytest.raises(AdmissionError) as refused:
            membership_services.request_membership(applicant, space)
        code = "membership_closed" if mode == "closed" else "membership_invite_required"
        assert (refused.value.status_code, str(refused.value.detail["code"])) == (400, code)
        assert snapshot() == before
        if mode == "closed":
            return
        invitation = membership_services.invite_membership(actor, space, applicant.email, member_role(space))
        membership_services.claim_invitation(applicant, invitation.pk)
    else:
        membership_services.request_membership(applicant, space)
    row = MembershipRequest.objects.get(makerspace=space, user=applicant)
    if BEHAVIOR[mode] == "vouch":
        assert row.state == "awaiting_vouches"
        voucher, _ = _voucher(space)
        vouch_for_request(voucher, row)
        row.refresh_from_db()
        assert (row.state, row.approved_at) == ("requested", None)
    if mode != "open":
        membership_services.approve_request(actor, row, member_role(space))
    row.refresh_from_db()
    charged = money == "priced"
    assert MembershipRequest.objects.filter(makerspace=space, user=applicant).count() == 1
    assert Payment.objects.filter(makerspace=space).count() == int(charged)
    assert ManualSettlement.objects.count() == 0
    if charged:
        payment = Payment.objects.get(makerspace=space)
        assert (payment.subject_type, payment.subject_id, payment.member_id, payment.amount,
                payment.currency, payment.status, payment.provider) == (
                    "membership_request", row.pk, applicant.pk, Decimal("20.00"), "usd", "pending", "unclaimed")
        assert (payment.checkout_url, payment.stripe_checkout_url) == ("", "")
        assert row.admission_payment_id == payment.pk
        if timing == "before_activation":
            assert row.state == "awaiting_payment"
            assert MakerspaceMembership.objects.filter(makerspace=space, user=applicant).count() == 0
            assert MembershipTerm.objects.filter(membership__user=applicant).count() == 0
            with django_capture_on_commit_callbacks(execute=True):
                mark_offline(payment, actor, settlement=settlement_details(reference="census-admission"))
            receipt = ManualSettlement.objects.get(payment=payment)
            payment.refresh_from_db()
            assert (payment.status, receipt.amount, receipt.reference, receipt.recorded_by_id) == (
                "paid_offline", Decimal("20.00"), "census-admission", actor.pk)
    row.refresh_from_db()
    assert row.state == "active"
    member = MakerspaceMembership.objects.get(makerspace=space, user=applicant)
    assert (member.status, member.track, member.assigned_role_id) == ("active", "community", member_role(space).pk)
    term = MembershipTerm.objects.get(membership=member)
    assert (term.plan_id, term.price, term.currency) == (plan.pk, Decimal("20.00") if charged else Decimal(0), "usd")
    assert AuditLog.objects.filter(action="membership.request_activated", target_id=str(row.pk)).count() == 1
    assert MakerspaceMembership.staff_tracks.filter(makerspace=space, user=applicant).count() == 0
    after = snapshot()
    if charged:
        with no_domain_writes():
            assert resume_after_payment(payment.pk) is None
        assert snapshot() == after
    with no_domain_writes(), pytest.raises(AdmissionError) as replay:
        membership_services.approve_request(actor, row, member_role(space))
    assert (replay.value.status_code, str(replay.value.detail["code"])) == (400, "membership_request_terminal")
    assert snapshot() == after
