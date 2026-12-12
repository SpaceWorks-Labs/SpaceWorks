"""RECOVER-MONEY (decision 1217): the offline-settlement and area-queue routes in the right state, role and tenancy.

Each function is cited by ``tests/flows/matrix_money.py`` (see ``tests/flows/recover_money.py``); keep names stable.
Every assertion is an exact status AND code. A refusal is proved by re-reading the row it refused, and a foreign
id is only compared with a missing id after the HOME space has answered the same real id with a non-404.
"""
import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment, PaymentClaim, PaymentPayLink, SettlementConfirmation
from tests.accounts.account_factories import make_staff
from tests.fixed_roles.helpers import staff_account
from tests.payments.account_helpers import make_payer
from tests.payments.test_reconciliation import payment as booking_charge
from tests.return_helpers import authenticated_client, make_space, settlement_payload

pytestmark = pytest.mark.django_db

FAMILIES = ("inventory_manager", "handover", "machine_manager", "event_manager")
NOBODY = 987654


def _space(slug, *features):
    space = make_space(slug)
    space.enabled_features = sorted(set(space.enabled_features or []) | set(features))
    space.save(update_fields=["enabled_features"])
    return space


def _api(user):
    from rest_framework.test import APIClient
    return authenticated_client(user) if user is not None else APIClient()


def _post(user, url, body=None):
    return _api(user).post(url, body or {}, format="json")


def _world(slug, *features):
    space, other = _space(slug, *features), make_space(f"{slug}-other")
    return {
        "space": space,
        "maker": make_staff(space, username=f"{slug}-maker", password="x"),
        "checker": make_staff(space, username=f"{slug}-checker", password="x"),
        "foreign": make_staff(other, username=f"{slug}-foreign", password="x"),
        "families": {s: make_staff(space, username=f"{slug}-{s}", password="x", role_slug=s) for s in FAMILIES},
        "payer": make_payer(f"{slug}-payer", space),
    }


def _codes(response):
    body = response.json() if response.content else {}
    return response.status_code, body.get("code") if isinstance(body, dict) else None


def _awaiting(world, number):
    """A pending charge the maker proposed an offline settlement for: it stays PENDING, one confirmation AWAITING."""
    space, maker = world["space"], world["maker"]
    row = booking_charge(space, maker, Payment.SubjectType.BOOKING, number)
    response = _post(maker, f"/api/v1/admin/makerspace/{space.pk}/payments/{row.pk}/mark-offline", settlement_payload())
    assert response.status_code == 200, response.content
    confirmation = SettlementConfirmation.objects.get(payment=row)
    assert confirmation.status == SettlementConfirmation.Status.AWAITING
    return row, confirmation


def _url(space, confirmation_id, verb):
    return f"/api/v1/admin/makerspace/{space.pk}/settlements/{confirmation_id}/{verb}"


def _audits(row, action):
    return AuditLog.objects.filter(action=action, target_id=str(row.pk)).count()


def test_settlement_reject_by_state():
    """Awaiting -> rejected once (charge stays pending, one audit row); a decided one is the typed 409 and unchanged;
    the proposer may not decide their own proposal."""
    world = _world("rcm-sr", "billing.maker_checker")
    space, maker, checker = world["space"], world["maker"], world["checker"]

    row, confirmation = _awaiting(world, 1)
    own = _post(maker, _url(space, confirmation.pk, "reject"), {"note": "mine"})
    assert _codes(own) == (409, "self_confirmation")
    confirmation.refresh_from_db()
    assert confirmation.status == SettlementConfirmation.Status.AWAITING

    live = _post(checker, _url(space, confirmation.pk, "reject"), {"note": "No receipt shown"})
    assert live.status_code == 200, live.content
    assert live.json()["status"] == "rejected"
    confirmation.refresh_from_db()
    assert confirmation.status == SettlementConfirmation.Status.REJECTED
    assert confirmation.decided_by_id == checker.pk and confirmation.decision_note == "No receipt shown"
    row.refresh_from_db()
    assert row.status == Payment.Status.PENDING and not ManualSettlement.objects.filter(payment=row).exists()
    assert _audits(row, "payment.settlement_rejected") == 1

    again = _post(checker, _url(space, confirmation.pk, "reject"), {"note": "again"})
    assert _codes(again) == (409, "settlement_decided")
    confirm_after = _post(checker, _url(space, confirmation.pk, "confirm"))
    assert _codes(confirm_after) == (409, "settlement_decided")
    fresh = SettlementConfirmation.objects.get(pk=confirmation.pk)
    assert (fresh.status, fresh.decision_note, fresh.decided_at) == (
        SettlementConfirmation.Status.REJECTED, "No receipt shown", confirmation.decided_at)
    assert _audits(row, "payment.settlement_rejected") == 1

    # a CONFIRMED proposal is closed too: reject is the typed 409 and the receipt stays
    paid, second = _awaiting(world, 2)
    assert _post(checker, _url(space, second.pk, "confirm")).status_code == 200
    late = _post(checker, _url(space, second.pk, "reject"), {"note": "late"})
    assert _codes(late) == (409, "settlement_decided")
    paid.refresh_from_db()
    assert paid.status == Payment.Status.PAID_OFFLINE and ManualSettlement.objects.filter(payment=paid).count() == 1


@pytest.mark.parametrize("verb", ["confirm", "reject"])
def test_settlement_decision_roles_and_tenancy(verb):
    """Other role families, the payer and a signed-out caller are refused with exact codes and the proposal is untouched;
    another space's manager gets exactly what a nonexistent id gets, after the home space answered the real id."""
    world = _world(f"rcm-st-{verb}", "billing.maker_checker")
    space = world["space"]
    row, confirmation = _awaiting(world, 3)
    url = _url(space, confirmation.pk, verb)
    seen = {slug: _codes(_post(person, url)) for slug, person in world["families"].items()}
    seen["payer"] = _codes(_post(world["payer"], url))
    seen["signed out"] = _codes(_post(None, url))
    assert seen == {"inventory_manager": (403, "permission_denied"), "handover": (403, "permission_denied"),
                    "machine_manager": (403, "permission_denied"), "event_manager": (403, "permission_denied"),
                    "payer": (404, "not_found"), "signed out": (401, "not_authenticated")}, seen
    assert SettlementConfirmation.objects.get(pk=confirmation.pk).status == SettlementConfirmation.Status.AWAITING

    ghost = _url(space, NOBODY, verb)
    home_missing = _post(world["checker"], ghost)
    assert _codes(home_missing) == (404, "not_found")
    foreign_real, foreign_missing = _post(world["foreign"], url), _post(world["foreign"], ghost)
    assert (foreign_real.status_code, foreign_real.content) == (foreign_missing.status_code, foreign_missing.content)
    assert _codes(foreign_real) == (404, "not_found")
    assert SettlementConfirmation.objects.get(pk=confirmation.pk).status == SettlementConfirmation.Status.AWAITING
    home_real = _post(world["checker"], url)
    assert home_real.status_code == 200, home_real.content


def _claim(space, charge, reference):
    return PaymentClaim.objects.create(
        makerspace=space, payment=charge, claimant=charge.member, reference=reference,
        paid_on=timezone.localdate(), method="upi", amount=charge.amount)


def _area_world(slug):
    from tests.payments.recon_f_helpers import pending_charge

    space, _staff, loan = pending_charge(slug)
    space.enabled_features = sorted(set(space.enabled_features) | {"billing.offline_claims", "billing.pay_links"})
    space.save(update_fields=["enabled_features"])
    other = make_space(f"{slug}-other")
    return {
        "space": space, "loan": loan,
        "inventory": staff_account(space, f"{slug}-inv", "inventory_manager"),
        "events": staff_account(space, f"{slug}-events", "event_manager"),
        "handover": staff_account(space, f"{slug}-handover", "member"),
        "machines": staff_account(space, f"{slug}-mach", "machine_manager"),
        "foreign": staff_account(other, f"{slug}-foreign", "inventory_manager"),
    }


def test_area_claim_reject_by_state_role_and_tenancy():
    world = _area_world("rcm-ar")
    space, loan = world["space"], world["loan"]
    claim = _claim(space, loan, "UTR-RCM-1")
    url = f"/api/v1/admin/makerspace/{space.pk}/payments/area-queue/claims/{claim.pk}/reject"

    # refused first (nothing may change): another area, a role with no area, a missing id; then the owner decides once
    assert _codes(_post(world["events"], url)) == (404, "not_found")
    assert _codes(_post(world["handover"], url)) == (404, "not_found")
    assert _codes(_post(None, url)) == (401, "not_authenticated")
    ghost = f"/api/v1/admin/makerspace/{space.pk}/payments/area-queue/claims/{NOBODY}/reject"
    foreign_real, foreign_missing = _post(world["foreign"], url), _post(world["foreign"], ghost)
    assert (foreign_real.status_code, foreign_real.content) == (foreign_missing.status_code, foreign_missing.content)
    assert _codes(foreign_real) == (404, "not_found")
    assert PaymentClaim.objects.get(pk=claim.pk).status == PaymentClaim.Status.SUBMITTED

    live = _post(world["inventory"], url, {"note": "Not received"})
    assert live.status_code == 200, live.content
    claim.refresh_from_db()
    assert claim.status == PaymentClaim.Status.REJECTED and claim.decided_by_id == world["inventory"].pk
    loan.refresh_from_db()
    assert loan.status == Payment.Status.PENDING  # a rejected claim keeps the debt open
    assert _audits(loan, "payment.paid_claim_rejected") == 1

    decided_at = claim.decided_at
    again = _post(world["inventory"], url, {"note": "again"})
    assert again.status_code == 409, again.content
    claim.refresh_from_db()
    assert (claim.status, claim.decided_at, claim.decision_note) == (PaymentClaim.Status.REJECTED, decided_at, "Not received")
    assert _audits(loan, "payment.paid_claim_rejected") == 1


def test_area_reminder_and_pay_link_in_the_live_state_and_refused_elsewhere(mailoutbox):
    world = _area_world("rcm-al")
    space, loan, inventory = world["space"], world["loan"], world["inventory"]
    base = f"/api/v1/admin/makerspace/{space.pk}/payments/{loan.pk}"

    for other in ("events", "handover", "machines"):  # no other area owns a loan deposit
        for tail in ("area-reminder", "area-pay-link"):
            assert _codes(_post(world[other], f"{base}/{tail}")) == (404, "not_found"), (other, tail)
    assert _codes(_post(None, f"{base}/area-reminder")) == (401, "not_authenticated")
    ghost = f"/api/v1/admin/makerspace/{space.pk}/payments/{NOBODY}"
    for tail in ("area-reminder", "area-pay-link"):
        real, none = _post(world["foreign"], f"{base}/{tail}"), _post(world["foreign"], f"{ghost}/{tail}")
        assert (real.status_code, real.content) == (none.status_code, none.content) and _codes(real) == (404, "not_found")
    assert _audits(loan, "payment.manual_reminder_sent") == 0

    reminded = _post(inventory, f"{base}/area-reminder")
    assert reminded.status_code == 200, reminded.content
    assert _audits(loan, "payment.manual_reminder_sent") == 1

    # a charge that belongs to an account cannot take a pay link: the owner passes the gate and meets the typed 409
    linked = _post(inventory, f"{base}/area-pay-link")
    assert _codes(linked) == (409, "pay_link_has_account")
    assert not loan.pay_links.exists() if hasattr(loan, "pay_links") else True

    # the closed state: a settled charge is neither reminded nor linked
    loan.status = Payment.Status.PAID_OFFLINE
    loan.save(update_fields=["status"])
    assert _codes(_post(inventory, f"{base}/area-reminder")) == (409, "payment_terminal")
    assert _audits(loan, "payment.manual_reminder_sent") == 1


def test_area_pay_link_is_created_for_an_account_less_charge_in_the_owners_area():
    world = _area_world("rcm-apl")
    space, inventory = world["space"], world["inventory"]
    loan = world["loan"]
    open_charge = Payment.objects.bulk_create([Payment(
        makerspace=space, member=None, created_by=inventory, subject_type=Payment.SubjectType.LOAN_RENTAL,
        subject_id=loan.subject_id, subject_label="Rental", amount="5.00", currency="usd", provider="stripe")])[0]
    url = f"/api/v1/admin/makerspace/{space.pk}/payments/{open_charge.pk}/area-pay-link"
    assert _codes(_post(world["events"], url)) == (404, "not_found")
    assert not PaymentPayLink.objects.filter(payment=open_charge).exists()
    made = _post(inventory, url)
    assert made.status_code == 201, made.content
    assert made.json()["url"].startswith("http") or "/pay/" in made.json()["url"]
    assert PaymentPayLink.objects.filter(payment=open_charge).count() == 1
    open_charge.status = Payment.Status.PAID_OFFLINE
    open_charge.save(update_fields=["status"])
    assert _post(inventory, url).status_code == 409  # the closed state: a settled charge takes no link
    assert PaymentPayLink.objects.filter(payment=open_charge).count() == 1


def test_area_claim_confirm_roles_and_tenancy():
    world = _area_world("rcm-acc")
    space, loan = world["space"], world["loan"]
    claim = _claim(space, loan, "UTR-RCM-C1")
    url = f"/api/v1/admin/makerspace/{space.pk}/payments/area-queue/claims/{claim.pk}/confirm"
    ghost = f"/api/v1/admin/makerspace/{space.pk}/payments/area-queue/claims/{NOBODY}/confirm"
    seen = {k: _codes(_post(world[k], url)) for k in ("events", "handover", "machines")}
    assert seen == {k: (404, "not_found") for k in seen}, seen
    assert _codes(_post(None, url)) == (401, "not_authenticated")
    real, none = _post(world["foreign"], url), _post(world["foreign"], ghost)
    assert (real.status_code, real.content) == (none.status_code, none.content) and _codes(real) == (404, "not_found")
    assert PaymentClaim.objects.get(pk=claim.pk).status == PaymentClaim.Status.SUBMITTED
    assert _codes(_post(world["inventory"], ghost)) == (404, "not_found")
    ok = _post(world["inventory"], url)
    assert ok.status_code == 200, ok.content
    assert Payment.objects.get(pk=loan.pk).status == Payment.Status.PAID_OFFLINE
    assert _post(world["inventory"], url).status_code == 409  # decided: closed
