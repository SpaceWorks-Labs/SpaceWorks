"""FLOW-MEMBER (decision 1133): uninstalling `membership` while money is live refuses or leaves the ledger intact."""
from datetime import timedelta

import pytest

from apps.makerspaces.module_install import ModuleInstallError, install_module, uninstall_module
from apps.makerspaces.membership_plan_services import run_membership_renewals
from apps.makerspaces.models import MembershipTerm
from apps.payments.models import Payment
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def _ledger(space):
    return sorted(Payment.objects.filter(makerspace=space).values_list("pk", "status", "amount", "currency"))


def test_uninstall_with_a_pending_renewal_charge_keeps_the_ledger(renewal_setup):  # noqa: F811
    space, manager, _, _, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    assert run_membership_renewals(now=now)["charged"] == 1
    before = _ledger(space)
    assert before and before[0][1] == "pending"
    try:
        uninstall_module(space, "membership", actor=manager)
    except ModuleInstallError:
        assert _ledger(space) == before  # refused: nothing changed
        return
    assert _ledger(space) == before  # allowed: the debt is still on the ledger, not voided
    # While the module is off no second charge is raised and the sweep does not touch the term or the debt.
    run_membership_renewals(now=now + timedelta(days=1))
    assert _ledger(space) == before
    term.refresh_from_db()
    assert term.status == "active"


def test_settlement_while_module_off_is_kept_and_the_term_opens_after_reinstall(renewal_setup):  # noqa: F811
    space, manager, _, _, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    run_membership_renewals(now=now)
    term.refresh_from_db()
    payment = term.renewal_payment
    try:
        uninstall_module(space, "membership", actor=manager)
    except ModuleInstallError:
        return  # refusing while money is live is an accepted outcome
    mark_offline(payment, manager, settlement_details())
    payment.refresh_from_db()
    assert payment.status == "paid_offline"  # money received is never lost
    assert not MembershipTerm.objects.filter(renewed_from=term).exists()  # nothing opened while off
    install_module(space, "membership", actor=manager)
    # Decision 1139: a prepaid renewal opens whatever auto-renew says. Uninstall prunes `membership.auto_renew`
    # and reinstall does not restore it, yet the paid term opens on the next sweep.
    space.refresh_from_db()
    assert "membership.auto_renew" not in space.enabled_features
    assert run_membership_renewals(now=now)["opened"] == 1
    assert MembershipTerm.objects.filter(renewed_from=term).count() == 1
    payment.refresh_from_db()
    assert payment.status == "paid_offline"


def test_open_admission_awaiting_payment_survives_uninstall_and_activates_after_reinstall():
    """Decision 1133: an admission with its payment pending keeps its money across an uninstall and reinstall."""
    from apps.makerspaces import membership_services
    from apps.makerspaces.membership_admission_payments import resume_after_payment
    from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
    from tests.makerspaces.test_membership_admission_matrix import _setup
    from tests.makerspaces.test_membership_j1 import member_role

    space, actor, applicant, plan, _policy = _setup("approval", True, "before_activation")
    row = MembershipRequest.objects.get(pk=membership_services.request_membership(applicant, space)["request_id"])
    membership_services.approve_request(actor, row, member_role(space))
    row.refresh_from_db()
    assert row.state == "awaiting_payment" and row.admission_payment.status == "pending"
    payment = row.admission_payment
    before = _ledger(space)
    try:
        uninstall_module(space, "membership", actor=actor)
    except ModuleInstallError:
        assert _ledger(space) == before and row.state == "awaiting_payment"  # refused: nothing changed
        return
    assert _ledger(space) == before  # allowed: the pending debt is still on the ledger
    mark_offline(payment, actor, settlement_details())  # money arrives while the module is off
    payment.refresh_from_db()
    assert payment.status == "paid_offline"
    row.refresh_from_db()
    assert row.state == "awaiting_payment"  # not activated, but not lost either
    assert not MakerspaceMembership.objects.filter(user=applicant, makerspace=space).exists()
    install_module(space, "membership", actor=actor)
    resume_after_payment(payment.pk)  # the settlement hook replays safely once the module is back
    row.refresh_from_db()
    assert row.state == "active"
    assert MakerspaceMembership.objects.filter(user=applicant, makerspace=space, status="active").exists()
    assert _ledger(space) == [(pk, "paid_offline" if pk == payment.pk else st, amt, cur) for pk, st, amt, cur in before]
