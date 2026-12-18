"""Decision 1132 (a): a purge refuses while the space still holds unsettled money (typed 409, amounts named)."""
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.makerspaces import lifecycle_purge_money as money
from apps.makerspaces.lifecycle_purge import purge
from apps.makerspaces.models import Makerspace
from apps.payments.models import Payment
from tests.payments.membership_rows import community_membership

pytestmark = pytest.mark.django_db


def _space(slug, archived=True):
    return Makerspace.objects.create(name=slug, slug=slug, enabled_modules=[],
                                     archived_at=timezone.now() if archived else None)


def _debt(lab, amount="5.00", currency="usd", status=Payment.Status.PENDING, routed_via=None):
    member = User.objects.create_user(f"payer-{User.objects.count()}")
    membership = community_membership(lab, member)  # a real subject that belongs to the payment's space
    return Payment.objects.create(
        makerspace=lab, via_makerspace=routed_via, member=member, created_by=member,
        subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP, subject_id=membership.pk,
        amount=Decimal(amount), currency=currency, status=status)


@pytest.fixture
def root():
    return User.objects.create_superuser(username="purge-money-root")


def test_a_pending_debt_refuses_the_purge_with_a_typed_409_naming_the_amount(root):
    lab = _space("owes-money")
    _debt(lab, "5.00", "usd")
    _debt(lab, "7.50", "usd")
    with pytest.raises(ValidationError) as caught:
        purge(lab, root)
    error = caught.value
    assert isinstance(error, money.PurgeRefusedUnsettledMoney)
    assert (error.status_code, error.code) == (409, "purge_refused_unsettled_money")
    assert error.amounts["pending_payments"] == {"usd": "12.50"}
    assert "12.50 USD" in str(error.messages[0])
    assert Makerspace.objects.filter(pk=lab.pk).exists() and Payment.objects.filter(makerspace=lab).count() == 2
    assert not AuditLog.objects.filter(action="makerspace.purge_started").exists()


def test_a_debt_routed_through_the_space_also_refuses(root):
    lab, other = _space("routes-money"), _space("owner-space", archived=False)
    _debt(other, "3.00", "eur", routed_via=lab)
    with pytest.raises(money.PurgeRefusedUnsettledMoney):
        purge(lab, root)


def test_settled_cancelled_and_failed_payments_do_not_block(root):
    lab = _space("all-settled")
    for status in (Payment.Status.PAID_ONLINE, Payment.Status.PAID_OFFLINE, Payment.Status.WAIVED, Payment.Status.CANCELED):
        _debt(lab, status=status)
    money.require_money_settled(lab)  # raises nothing
    assert money.unsettled_money(lab) == {"pending_payments": {}, "open_event_payouts_minor": {}}


def test_a_migrated_out_space_is_exempt_because_its_money_travelled_in_the_dump(root, monkeypatch):
    lab = _space("moved-out")
    _debt(lab)
    monkeypatch.setattr("apps.tenant_migration.cutover.has_active_migrated_out_handoff", lambda pk: True)
    money.require_money_settled(lab)


def test_a_space_that_is_not_archived_is_still_refused_first(root):
    lab = _space("not-archived", archived=False)
    _debt(lab)
    with pytest.raises(ValidationError) as caught:
        purge(lab, root)
    assert not isinstance(caught.value, money.PurgeRefusedUnsettledMoney)


def test_a_clean_space_still_purges(root):
    lab = _space("clean-space")
    purge(lab, root)
    assert not Makerspace.objects.filter(pk=lab.pk).exists()


def test_the_purge_route_answers_the_typed_money_refusal_with_its_amounts(root):
    from tests.r2_superadmin_local.helpers import api

    lab = _space("owes-over-http")
    _debt(lab, "5.00", "usd")
    _debt(lab, "7.50", "usd")
    _debt(lab, "2.00", "eur")
    response = api(root).post(f"/api/v1/admin/platform/spaces/{lab.pk}/purge", {"confirm_slug": lab.slug}, format="json")
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "purge_refused_unsettled_money"
    assert body["amounts"] == {"pending_payments": {"usd": "12.50", "eur": "2.00"}, "open_event_payouts_minor": {}}
    assert "12.50 USD" in body["detail"]
    assert Makerspace.objects.filter(pk=lab.pk).exists() and Payment.objects.filter(makerspace=lab).count() == 3


def test_a_plain_lifecycle_refusal_keeps_its_generic_code_and_gains_no_amounts(root):
    from tests.r2_superadmin_local.helpers import api

    lab = _space("plain-refusal", archived=False)
    response = api(root).post(f"/api/v1/admin/platform/spaces/{lab.pk}/purge", {"confirm_slug": lab.slug}, format="json")
    assert response.status_code == 409 and response.json()["code"] == "space_not_archived"
    assert "amounts" not in response.json()
