"""Existing borrower debt survives optional modules and access restrictions (260 G-1)."""
import pytest
from django.urls import reverse

from apps.makerspaces.models import MakerspaceMembership
from apps.payments.member_access import member_may_see_own_charges
from tests.accounts.account_factories import make_membership
from tests.payments.recon_f_helpers import pending_charge
from tests.payments.route_support_cx11b_g5 import no_domain_writes, personal_client
from tests.payments.test_cross_audit_ledger_states_cx9_wp5 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("access", ["active", "restricted", "suspended"])
@pytest.mark.parametrize("disabled", ["membership", "member_accounts", "payments", "charges.enabled", "charges.loans"])
def test_account_only_owner_keeps_exact_own_debt_history_across_switch_restore(native, access, disabled):
    space, staff, payment = pending_charge("wp5-owner-debt", provider="unclaimed")
    payer = payment.member
    assert MakerspaceMembership.objects.filter(user=payer, makerspace=space).count() == 0
    payer.access_status = access
    payer.save(update_fields=["access_status"])
    caller = personal_client(payer, space, native)
    # The staff account has its own membership but never owns this borrower's debt.
    make_membership(staff, space)
    other = personal_client(staff, space, native)
    field = "enabled_features" if "." in disabled else "enabled_modules"
    original = sorted(set(getattr(space, field)) | {disabled})
    before = snapshot()
    url = reverse("member-payment-history", kwargs={"makerspace_id": space.pk})
    for off in (False, True, False):
        setattr(space, field, [value for value in original if value != disabled] if off else original)
        space.save(update_fields=[field])
        with no_domain_writes():
            response, nonowner = caller.get(url), other.get(url)
        assert response.status_code == 200
        assert [(row["id"], row["amount"], row["currency"], row["status"]) for row in response.json()] == [
            (payment.pk, "10.00", "usd", "pending")]
        assert (nonowner.status_code, nonowner.json()) == (200, [])
        assert snapshot() == before


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_revoked_membership_keeps_owner_history_of_their_own_debt(native):
    # Decision 2382: a former member still reads their own old charge.
    space, _staff, payment = pending_charge("wp5-revoked-owner", provider="unclaimed")
    payer = payment.member
    membership = make_membership(payer, space)
    caller = personal_client(payer, space, native)
    # The membership's real statuses, rather than a fabricated account kind, decide access.
    membership.status = "revoked"
    membership.save(update_fields=["status"])
    before = snapshot()
    with no_domain_writes():
        response = caller.get(reverse("member-payment-history", kwargs={"makerspace_id": space.pk}))
    assert response.status_code == 200
    assert [(row["id"], row["status"]) for row in response.json()] == [(payment.pk, "pending")]
    assert snapshot() == before


def test_inactive_account_cannot_use_account_only_payment_exception():
    space, _staff, payment = pending_charge("wp5-inactive-owner", provider="unclaimed")
    payer = payment.member
    payer.is_active = False
    payer.save(update_fields=["is_active"])
    before = snapshot()
    with no_domain_writes():
        assert member_may_see_own_charges(payer, space.pk) is False
    assert snapshot() == before
