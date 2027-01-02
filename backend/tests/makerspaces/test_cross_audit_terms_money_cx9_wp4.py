"""Staff term charges keep frozen prices and one ledger row without the rail."""
from decimal import Decimal

import pytest

from apps.audit.models import AuditLog
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.membership_term_charges import raise_term_start
from apps.makerspaces.models import Makerspace, MembershipPlan
from apps.payments.models import Payment
from tests.accounts.account_factories import make_membership, make_staff
from tests.return_helpers import make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_membership]


@pytest.mark.parametrize("currency,price,expected", [("usd", "12.345", "12.35"),
                                                   ("kwd", "1.234", "1.23"), ("jpy", "10.500", "11")])
@pytest.mark.parametrize("charge_gate", ["on", "charges.enabled", "charges.membership", "zero"])
def test_term_start_records_exact_frozen_currency_amount_once_or_stays_free(currency, price, expected, charge_gate):
    space = Makerspace.objects.create(name="WP4 term", slug="wp4-term", enabled_modules=["member_accounts", "membership"],
        enabled_features=["charges.enabled", "charges.membership"])
    actor = make_staff(space, username="wp4-term-manager", access_status="active")
    person = make_user("wp4-term-person", access_status="active")
    membership = make_membership(person, space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Frozen term", interval="monthly",
                                         amount=Decimal("0") if charge_gate == "zero" else Decimal(price), currency=currency)
    term = create_term(actor, membership, plan)
    if charge_gate.startswith("charges."):
        space.enabled_features.remove(charge_gate)
        space.save(update_fields=["enabled_features"])
        term.membership.makerspace = space
    # A later catalogue edit must never increase a previously frozen term.
    MembershipPlan.objects.filter(pk=plan.pk).update(amount=Decimal("999"))
    for _ in range(2):
        payment = raise_term_start(actor, term)
        if charge_gate != "on":
            assert payment is None
        else:
            payment.refresh_from_db()
            assert (payment.amount, payment.currency, payment.provider, payment.status, payment.member_id) == (
                Decimal(expected), currency, "unclaimed", "pending", person.pk)
            assert (payment.stripe_checkout_session_id, payment.stripe_payment_intent_id) == (None, None)
    count = 1 if charge_gate == "on" else 0
    assert Payment.objects.filter(makerspace=space).count() == count
    assert AuditLog.objects.filter(action="membership.term_charge_raised", target_id=str(term.pk)).count() == count
    term.refresh_from_db()
    assert term.price == (Decimal("0") if charge_gate == "zero" else Decimal(price))
    assert term.currency == currency and term.status == "active"


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("state", ["restricted", "suspended"])
@pytest.mark.parametrize("membership_on", [False, True])
def test_restricted_payer_keeps_only_own_debt_with_membership_off_and_after_revocation(native, state, membership_on):
    from apps.accounts.models import User
    from apps.makerspaces.models import MakerspaceMembership
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
    from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
    from tests.notifications.test_object_switches_cx11b_p2 import personal_client
    from tests.payments.test_borrower_charge_visibility import _loan_deposit
    space = live_space("wp4-payer", MODULE_KEYS)
    owner = make_user("wp4-payer-owner", access_status="active")
    other = make_user("wp4-payer-other", access_status="active")
    membership = make_membership(owner, space)
    debt = _loan_deposit(space, owner, amount="12.50")
    _loan_deposit(space, other, amount="99.00")
    client = personal_client(owner, space, native)
    if not membership_on:
        switch(space, "membership")
    User.objects.filter(pk=owner.pk).update(access_status=state)
    owner.refresh_from_db()
    before, audits = list(Payment.objects.order_by("pk").values()), AuditLog.objects.count()
    url = f"/api/v1/member/makerspaces/{space.pk}/payments"
    with no_domain_writes():
        response = client.get(url)
    assert response.status_code == 200
    assert [(row["id"], row["amount"]) for row in response.data] == [(debt.pk, "12.50")]
    MakerspaceMembership.objects.filter(pk=membership.pk).update(status="revoked")
    # Decision 2382: the debt outlives the membership. A removed member reads their own charge and nothing
    # else; every other member page asks for an active membership.
    with no_domain_writes():
        former = client.get(url)
        elsewhere = client.get(f"/api/v1/member/makerspaces/{space.pk}/activity")
    assert former.status_code == 200
    assert [(row["id"], row["amount"]) for row in former.data] == [(debt.pk, "12.50")]
    if native:  # the phone's typed answer for a held account (decision 260)
        assert (elsewhere.status_code, elsewhere.data["code"]) == (401, f"account_{state}")
    else:
        assert elsewhere.status_code in {403, 404}
    assert list(Payment.objects.order_by("pk").values()) == before
    assert AuditLog.objects.count() == audits
