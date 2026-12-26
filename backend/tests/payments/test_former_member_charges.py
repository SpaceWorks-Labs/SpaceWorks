"""Decision 2382 (PostgreSQL): a former member, also a removed one, sees and pays their OWN old charges; nothing else opens."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.tokens import SpaceWorksRefreshToken
from apps.makerspaces.membership_revocation import revoke_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipTerm
from apps.payments.checkout_subject import PaymentSubjectCancelled, require_payable_subject
from apps.payments.models import Payment, PaymentClaim, RefundCase
from apps.payments.offline_claims import ClaimConflict, confirm_claim, submit_claim
from apps.payments.services_webhooks import apply_webhook_event
from tests.api_r2.test_native_payments_0120 import _intent, _member_client, _payments, _stub_stripe
from tests.makerspaces.test_b05_r13_leave_then_decide import _member_who_owes
from tests.payments.account_helpers import make_payer
from tests.payments.recon_f_helpers import pending_charge
from tests.payments.test_borrower_charge_visibility import _borrower, _loan_deposit
from tests.payments.test_mobile_payments import configured_payment
from tests.return_helpers import authenticated_client, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_payments_ledger]

REVOKED = {"status": "revoked", "revoked_at": timezone.now()}


def _remove(member, space):
    MakerspaceMembership.objects.filter(user=member, makerspace=space).update(**REVOKED)


def _removed(slug):
    space = make_space(slug)
    member = make_payer(f"{slug}-member", space)
    _remove(member, space)
    return space, member


def _web_client(member):
    """A browser session as sign-in issues it, carried as a real bearer token."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {SpaceWorksRefreshToken.for_user(member).access_token}")
    return client


def _client(member, space, native):
    return _member_client(member, space) if native else authenticated_client(member)


def _still_out(member, space):
    assert MakerspaceMembership.objects.get(user=member, makerspace=space).status == "revoked"
    assert not MembershipTerm.objects.filter(membership__user=member, membership__makerspace=space,
                                             status=MembershipTerm.Status.ACTIVE).exists()


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_a_removed_member_reads_their_own_charge_and_how_to_settle_it_without_a_rail(native):
    space, member = _removed("former-reads")
    debt = _loan_deposit(space, member)
    client = _client(member, space, native)
    listed = client.get(_payments(space))
    assert listed.status_code == 200, listed.data
    assert [(row["id"], row["status"], row["amount"]) for row in listed.data] == [(debt.pk, "pending", "25.00")]
    assert listed.data[0]["online_payment_available"] is False and "offline_collection" in listed.data[0]
    usage = client.get(f"/api/v1/member/makerspaces/{space.pk}/my-usage")
    assert usage.status_code == 200, usage.data
    assert set(usage.data) == {"usage_available", "payments"} and usage.data["usage_available"] is False
    assert usage.data["payments"]["outstanding_by_currency"] == {"usd": "25.00"}


def test_a_removed_member_pays_on_the_web_and_a_second_try_finds_nothing_to_pay():
    space, member = _removed("former-web")
    debt = _loan_deposit(space, member)
    Payment.objects.filter(pk=debt.pk).update(
        provider="stripe", stripe_checkout_session_id="cs_former", stripe_checkout_url="https://example.test/former")
    url, client = f"{_payments(space)}/{debt.pk}/checkout", authenticated_client(member)
    first, second = client.post(url), client.post(url)
    assert (first.status_code, second.status_code) == (200, 200)
    assert first.data == second.data == {"checkout_url": "https://example.test/former"}
    Payment.objects.filter(pk=debt.pk).update(status=Payment.Status.PAID_ONLINE)
    assert client.post(url).status_code == 404
    _still_out(member, space)


def test_a_removed_member_pays_on_the_phone_once_and_stays_out(monkeypatch):
    space = make_space("former-phone")
    member = make_payer("former-phone-member", space)
    payment = configured_payment(space, member)
    _remove(member, space)
    created = _stub_stripe(monkeypatch, "pi_former")
    client = _member_client(member, space)
    first, second = client.post(_intent(space, payment)), client.post(_intent(space, payment))
    assert first.status_code == second.status_code == 200, first.data
    assert first.data == second.data and len(created) == 1
    event = {"id": "evt_former", "type": "payment_intent.succeeded",
             "data": {"object": {"id": "pi_former", "amount_received": 1250, "currency": "usd"}}}
    apply_webhook_event(space, event)
    apply_webhook_event(space, event)
    assert [row["status"] for row in client.get(_payments(space)).data] == ["paid_online"]
    assert client.post(_intent(space, payment)).status_code == 404
    _still_out(member, space)


def _address(name, space):
    namespace = "hardware_requests:" if name == "member-borrowing-history" else ""
    return reverse(namespace + name, kwargs={"makerspace_id": space.pk})


CLOSED = ("member-activity", "member-account-membership", "member-account-renewal", "member-account-profile",
          "member-allowances", "member-card", "member-directory", "member-machine-access",
          "member-borrowing-history", "member-membership-history", "member-event-history")


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_owning_a_charge_opens_no_member_page(native):
    space, member = _removed("former-closed")
    debt = _loan_deposit(space, member)
    client = _client(member, space, native)
    assert client.get(_payments(space)).status_code == 200
    answers = {name: client.get(_address(name, space)).status_code for name in CLOSED}
    assert {name: code for name, code in answers.items() if code not in (403, 404)} == {}
    renew = client.post(reverse("member-account-renewal", kwargs={"makerspace_id": space.pk}), {}, format="json")
    assert renew.status_code in (403, 404)
    Payment.objects.filter(pk=debt.pk).update(status=Payment.Status.PAID_OFFLINE, subject_type="loan_late_fee")
    row = client.get(_payments(space)).data[0]
    assert row["refund_requestable"] is False
    asked = client.post(f"{_payments(space)}/{debt.pk}/refund-request", {"reason": "please"}, format="json")
    assert asked.status_code == 403 and not RefundCase.objects.exists()
    _still_out(member, space)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_other_peoples_charges_and_other_spaces_stay_closed(native):
    space, member = _removed("former-scope")
    _loan_deposit(space, member)
    theirs = _loan_deposit(space, _borrower(space, "former-scope-other"))
    client = _client(member, space, native)
    assert theirs.pk not in [row["id"] for row in client.get(_payments(space)).data]
    for step in ("checkout", "mobile-intent"):
        assert client.post(f"{_payments(space)}/{theirs.pk}/{step}").status_code == (
            403 if step == "mobile-intent" and not native else 404)
    # The debt in one space opens nothing in another, on either side.
    elsewhere, _ = _removed("former-scope-elsewhere")
    assert _client(member, elsewhere, native).get(_payments(elsewhere)).status_code == 403
    stranger = _borrower(space, "former-scope-stranger")
    assert _client(stranger, space, native).get(_payments(space)).status_code == 403


def test_a_removed_member_without_a_charge_is_still_refused():
    space, member = _removed("former-no-charge")
    assert authenticated_client(member).get(_payments(space)).status_code == 403
    assert authenticated_client(member).get(f"/api/v1/member/makerspaces/{space.pk}/my-usage").status_code == 403


def test_a_deactivated_account_stays_refused():
    space, _staff, payment = pending_charge("former-deactivated", provider="unclaimed")
    # Real tokens, not force_authenticate: that keeps the user object in memory and skips the sign-in checks.
    clients = [_web_client(payment.member), _member_client(payment.member, space)]
    assert [client.get(_payments(space)).status_code for client in clients] == [200, 200]
    type(payment.member).objects.filter(pk=payment.member_id).update(is_active=False)
    for client in clients:
        assert client.get(_payments(space)).status_code in (401, 403)


def test_a_closed_space_lists_the_charges_of_somebody_who_had_left():
    space, member = _removed("former-archived")
    _loan_deposit(space, member)
    type(space).objects.filter(pk=space.pk).update(archived_at=timezone.now())
    client = authenticated_client(member)
    found = client.get("/api/v1/member/archived-payments")
    assert [(row["makerspace"]["id"], row["pending_count"], row["total_count"]) for row in found.data] == [(space.pk, 1, 1)]
    assert client.get(_payments(space)).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_dues_paid_after_leaving_open_a_refund_case_and_no_membership():
    """2376 and 2380: the money of a membership that is over goes before staff; it never brings it back."""
    space, staff, person, membership, payment = _member_who_owes("makerspace_membership")
    space.enabled_features = sorted({*space.enabled_features, "billing.offline_claims"})
    space.save(update_fields=["enabled_features"])
    said = authenticated_client(person).post(f"{_payments(space)}/{payment.pk}/paid-claim",
                                             {"reference": "UTR-2382-A", "paid_on": timezone.localdate().isoformat()},
                                             format="json")
    assert said.status_code == 201, said.data
    MakerspaceMembership.objects.filter(pk=membership.pk).update(**REVOKED)
    # Leaving cancels the term as well; the row update above does not do that by itself.
    MembershipTerm.objects.filter(membership=membership).update(status=MembershipTerm.Status.CANCELLED)
    # Staff still check it: the person sees that, and is offered no second way to pay.
    row, = authenticated_client(person).get(_payments(space)).data
    assert (row["id"], row["offline_collection"]["claim"]["status"]) == (payment.pk, "submitted")
    assert row["online_payment_available"] is False and row["offline_collection"]["claimable"] is False
    confirm_claim(actor=staff, makerspace_id=space.pk, claim_id=PaymentClaim.objects.get().pk)
    case = RefundCase.objects.get()
    assert (case.payment_id, case.kind, case.status, case.due_amount) == (payment.pk, "due", "open", payment.amount)
    _still_out(person, space)


def _expired_with_an_unpaid_renewal():
    space, staff, person, membership, renewal = _member_who_owes("membership_term")
    past = timezone.now() - timedelta(days=1)
    MembershipTerm.objects.filter(membership=membership).update(
        status="expired", starts_at=past - timedelta(days=30), ends_at=past, renewal_payment=renewal)
    space.enabled_features = sorted({*space.enabled_features, "billing.offline_claims"})
    space.save(update_fields=["enabled_features"])
    return space, staff, person, membership, renewal


@pytest.mark.parametrize("real_debt", [False, True], ids=["renewal-only", "with-a-loan-debt"])
def test_a_renewal_that_can_open_no_term_is_neither_listed_nor_payable(real_debt):
    space, _staff, person, membership, renewal = _expired_with_an_unpaid_renewal()
    debt = _loan_deposit(space, person) if real_debt else None
    # Not through the leaving itself: nothing cancelled this charge, as with Membership switched off.
    MakerspaceMembership.objects.filter(pk=membership.pk).update(**REVOKED)
    web, phone = authenticated_client(person), _member_client(person, space)
    listed = web.get(_payments(space))
    assert listed.status_code == (200 if real_debt else 403)
    usage = web.get(f"/api/v1/member/makerspaces/{space.pk}/my-usage")
    if real_debt:
        assert [row["id"] for row in listed.data] == [debt.pk]
        assert usage.data["payments"]["outstanding_by_currency"] == {"usd": "25.00"}
    else:
        assert usage.status_code == 403
    url = f"{_payments(space)}/{renewal.pk}"
    assert web.post(f"{url}/checkout").status_code in (403, 404)
    assert phone.post(f"{url}/mobile-intent").status_code in (403, 404)
    said = web.post(f"{url}/paid-claim", {"reference": "UTR-D1-A", "paid_on": timezone.localdate().isoformat()}, format="json")
    assert said.status_code == 404 and not PaymentClaim.objects.exists()
    # The ways that do not go through the list (a pay link, an open screen) give the same answer.
    with pytest.raises(PaymentSubjectCancelled):
        require_payable_subject(renewal)
    with pytest.raises(ClaimConflict) as refused:
        submit_claim(renewal, claimant=person, reference="UTR-D1-B", paid_on=timezone.localdate())
    assert refused.value.detail["code"] == "payment_subject_cancelled"


def test_leaving_cancels_the_unpaid_renewal_of_an_expired_term():
    _space, staff, _person, membership, renewal = _expired_with_an_unpaid_renewal()
    revoke_membership(staff, membership)
    renewal.refresh_from_db()
    assert renewal.status == Payment.Status.CANCELED


def test_the_renewal_of_an_active_member_stays_payable():
    space, _staff, person, _membership, renewal = _expired_with_an_unpaid_renewal()
    require_payable_subject(renewal)
    assert [row["id"] for row in authenticated_client(person).get(_payments(space)).data] == [renewal.pk]
