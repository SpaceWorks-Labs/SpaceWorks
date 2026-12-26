"""Regression coverage for cancellations of renewals paid with legacy volunteer credits."""

from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection, transaction
from django.urls import reverse
from django.utils import timezone

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import VolunteerCredit
from apps.payments.models import Payment
from tests.makerspaces.l4_helpers import features_off, features_on
from tests.money_modes.test_volunteer_credit import _world
from tests.return_helpers import authenticated_client, make_member, make_space

pytestmark = pytest.mark.django_db


def _legacy_apply(credit, applied_at):
    credit.status = "used"
    credit.applied_amount = credit.amount
    credit.applied_at = applied_at
    credit.save(update_fields=["status", "applied_amount", "applied_at"])
    # The old event recorded the applied value but no renewal or currency.
    audit.record(None, "membership.volunteer_credit_applied", makerspace=credit.makerspace, target=credit,
                 meta={"payment_id": None, "applied_amount": str(credit.applied_amount)})


def _legacy_renewal(*, record_coverage=True, other_space=None):
    space, staff, member, plan, membership = _world()
    term = create_term(staff, membership, plan)
    amounts = (Decimal("7.50"), plan.renewal_price - Decimal("7.50"))
    with transaction.atomic():
        credits = [
            VolunteerCredit.objects.create(
                makerspace=space, member=member, kind="discount", currency=plan.currency,
                minutes_converted=60, amount=amount,
            )
            for amount in amounts
        ]
        foreign = VolunteerCredit.objects.create(
            makerspace=other_space, member=member, kind="discount", currency=plan.currency, amount=amounts[0],
        ) if other_space else None
        applied_at = timezone.now()
        for credit in credits:
            _legacy_apply(credit, applied_at)
        if foreign is not None:
            _legacy_apply(foreign, applied_at)
        term.renewal_covered_at = timezone.now()
        term.save(update_fields=["renewal_covered_at"])
        if record_coverage:
            audit.record(None, "membership.renewal_raised", makerspace=space, target=term,
                         meta={"membership_id": membership.pk, "term_id": term.pk,
                               "payment_id": None, "covered_by_credit": True})
    return space, staff, term, credits, foreign


def test_cancellation_restores_the_legacy_batch_at_its_original_value():
    space, staff, term, credits, _ = _legacy_renewal()
    plan = term.plan
    historical_currency = plan.currency
    plan.renewal_amount = plan.renewal_price * 2
    plan.save(update_fields=["renewal_amount"])

    response = authenticated_client(staff).post(reverse("admin-membership-term-cancel", args=[term.pk]))

    assert (response.status_code, response.data.get("code")) == (200, None)
    assert response.data["status"] == "cancelled"
    term.refresh_from_db()
    assert term.renewal_covered_at is None
    assert not Payment.objects.filter(makerspace=space, subject_type="membership_term", subject_id=term.pk).exists()
    for credit in credits:
        assert list(VolunteerCredit.objects.filter(split_from=credit).values_list(
            "status", "amount", "currency", "minutes_converted",
        )) == [("available", credit.applied_amount, historical_currency, 0)]
        assert AuditLog.objects.filter(
            makerspace=space, target_id=str(credit.pk), action="membership.volunteer_credit_restored",
            meta__renewal_term_id=term.pk,
        ).count() == 1


@pytest.mark.parametrize("record_coverage", [False, True])
def test_an_unconfirmed_credit_batch_leaves_the_renewal_cancellation_pending(record_coverage):
    space, staff, term, credits, _ = _legacy_renewal(record_coverage=False)
    newer_credit = VolunteerCredit.objects.create(
        makerspace=space, member=term.membership.user,
        kind="discount", currency=term.currency, amount=term.plan.renewal_price,
    )
    _legacy_apply(newer_credit, timezone.now())
    term.renewal_covered_at = timezone.now()
    term.save(update_fields=["renewal_covered_at"])
    if record_coverage:
        audit.record(None, "membership.renewal_raised", makerspace=space, target=term,
                     meta={"membership_id": term.membership_id, "term_id": term.pk,
                           "payment_id": None, "covered_by_credit": True})

    response = authenticated_client(staff).post(reverse("admin-membership-term-cancel", args=[term.pk]))

    assert (response.status_code, response.data.get("code")) == (200, None)
    assert [row["id"] for row in response.data["renewal_credit_review"]["candidates"]] == [
        credit.pk for credit in [*credits, newer_credit]
    ]
    client = authenticated_client(staff)
    url = reverse("admin-membership-term-cancel", args=[term.pk])
    mixed = client.post(url, {"credit_review": {"credit_ids": [credits[0].pk, newer_credit.pk],
                                                "currency": term.currency}}, format="json")
    assert (mixed.status_code, mixed.data.get("code")) == (409, "renewal_credit_batch_mismatch")
    term.refresh_from_db()
    assert term.renewal_covered_at is not None
    assert not VolunteerCredit.objects.filter(split_from__in=[*credits, newer_credit]).exists()


def test_repeated_member_cancellation_creates_one_replacement_per_used_credit():
    space, _, term, credits, _ = _legacy_renewal()
    features_on(space, "self_service")
    space.enabled_modules = sorted({*space.enabled_modules, "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    client = authenticated_client(term.membership.user)
    url = reverse("member-account-cancel", args=[space.pk])
    responses = [client.post(url, {"reason": "Finishing membership"}, format="json") for _ in range(2)]

    assert [(response.status_code, response.data.get("code")) for response in responses] == [(200, None), (200, None)]
    assert responses[0].data["renewal_cancelled_at"] == responses[1].data["renewal_cancelled_at"]
    assert list(VolunteerCredit.objects.filter(split_from__in=credits).order_by("split_from_id").values_list(
        "split_from_id", "amount",
    )) == [(credit.pk, credit.applied_amount) for credit in credits]


def test_recovery_stays_in_the_term_space_even_for_the_same_member_and_timestamp():
    other_space = make_space("lim-a-foreign")
    other_staff = make_member("lim-a-foreign-manager", other_space)
    space, staff, term, credits, foreign = _legacy_renewal(other_space=other_space)
    url = reverse("admin-membership-term-cancel", args=[term.pk])
    refused = authenticated_client(other_staff).post(url)

    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    term.refresh_from_db()
    assert term.renewal_covered_at is not None

    cancelled = authenticated_client(staff).post(url)

    assert (cancelled.status_code, cancelled.data.get("code")) == (200, None)
    replacements = VolunteerCredit.objects.filter(split_from__in=[foreign, *credits])
    assert replacements.count() == len(credits)
    assert set(replacements.values_list("makerspace_id", flat=True)) == {space.pk}
    assert set(replacements.values_list("split_from_id", flat=True)) == {credit.pk for credit in credits}


def test_review_is_visible_to_the_member_and_resolves_only_verified_in_tenant_credits():
    other = make_space("lim-a-review-foreign")
    other_staff = make_member("lim-a-review-manager", other)
    space, staff, term, credits, foreign = _legacy_renewal(record_coverage=False, other_space=other)
    features_on(space, "self_service")
    space.enabled_modules = sorted({*space.enabled_modules, "member_accounts"})
    space.save(update_fields=["enabled_modules"])
    member_client = authenticated_client(term.membership.user)
    cancel_url = reverse("member-account-cancel", args=[space.pk])
    for _ in range(2):
        response = member_client.post(cancel_url, {"reason": "Finishing membership"}, format="json")
        assert (response.status_code, response.data.get("code")) == (200, None)
        assert response.data["renewal_credit_review_pending"] is True
        assert "renewal_credit_review" not in response.data
    assert not VolunteerCredit.objects.filter(split_from__in=credits).exists()
    assert AuditLog.objects.filter(makerspace=space, target_type="makerspaces.membershipterm", target_id=str(term.pk),
                                   action="membership.renewal_credit_review_opened").count() == 1
    activity_url = reverse("member-activity", args=[space.pk])
    features_off(space, "self_service")
    displayed = member_client.get(activity_url)
    assert (displayed.status_code, displayed.data.get("code")) == (200, None)
    assert [notice["level"] for notice in displayed.data["notices"]
            if notice["event"] == "renewal_credit_review_pending"] == ["info"]
    features_on(space, "self_service")

    staff_client = authenticated_client(staff)
    terms_url = reverse("admin-membership-terms", args=[term.membership_id])
    terms = staff_client.get(terms_url)
    assert (terms.status_code, [row.get("code") for row in terms.data]) == (200, [None])
    review = terms.data[0]["renewal_credit_review"]
    assert review["can_resolve"] is True
    assert [(row["id"], Decimal(row["amount"]), row["currency"]) for row in review["candidates"]] == [
        (credit.pk, credit.applied_amount, credit.currency) for credit in credits
    ]

    url = reverse("admin-membership-term-cancel", args=[term.pk])
    decision = {"credit_review": {"credit_ids": [credit.pk for credit in credits], "currency": term.currency}}
    hidden = authenticated_client(other_staff).post(url, decision, format="json")
    assert (hidden.status_code, hidden.data.get("code")) == (404, "not_found")
    invalid = staff_client.post(url, {"credit_review": {"credit_ids": [foreign.pk], "currency": term.currency}}, format="json")
    assert (invalid.status_code, invalid.data.get("code")) == (409, "renewal_credit_candidates_changed")
    wrong_currency = staff_client.post(url, {"credit_review": {**decision["credit_review"], "currency": "eur"}}, format="json")
    assert (wrong_currency.status_code, wrong_currency.data.get("code")) == (409, "renewal_credit_currency_mismatch")
    assert not VolunteerCredit.objects.filter(split_from__in=[foreign, *credits]).exists()

    done = staff_client.post(url, decision, format="json")
    assert (done.status_code, done.data.get("code")) == (200, None)
    assert done.data["status"] == "active"
    assert done.data["renewal_credit_review"] is None
    repeated = staff_client.post(url, decision, format="json")
    assert (repeated.status_code, repeated.data.get("code")) == (409, "renewal_credit_review_not_pending")
    assert set(VolunteerCredit.objects.filter(split_from__in=[foreign, *credits]).values_list("split_from_id", "amount")) == {
        (credit.pk, credit.applied_amount) for credit in credits
    }
    assert VolunteerCredit.objects.filter(split_from__in=credits).count() == len(credits)
    assert AuditLog.objects.filter(makerspace=space, actor=staff, target_type="makerspaces.membershipterm",
                                   target_id=str(term.pk), action="membership.renewal_credit_review_resolved").count() == 1
    member_view = member_client.get(reverse("member-account-membership", args=[space.pk]))
    assert (member_view.status_code, member_view.data.get("code")) == (200, None)
    assert member_view.data["renewal_credit_review_pending"] is False
    cleared = member_client.get(activity_url)
    assert (cleared.status_code, cleared.data.get("code")) == (200, None)
    assert "renewal_credit_review_pending" not in {notice["event"] for notice in cleared.data["notices"]}


def test_backfill_links_live_coverage_without_restoring_it_and_is_idempotent():
    space, staff, term, credits, _ = _legacy_renewal()
    backfill = import_module("apps.makerspaces.migrations.0169_backfill_renewal_credit").backfill
    for _ in range(2):
        backfill(apps, SimpleNamespace(connection=connection))

    linked = VolunteerCredit.objects.filter(applied_renewal_term=term).order_by("pk")
    assert list(linked.values_list("pk", "applied_renewal_currency")) == [(credit.pk, credit.currency) for credit in credits]
    assert not VolunteerCredit.objects.filter(split_from__in=credits).exists()
    assert AuditLog.objects.filter(makerspace=space, action="membership.volunteer_credit_renewal_linked").count() == len(credits)

    response = authenticated_client(staff).post(reverse("admin-membership-term-cancel", args=[term.pk]))
    assert (response.status_code, response.data.get("code")) == (200, None)
    assert VolunteerCredit.objects.filter(split_from__in=credits).count() == len(credits)


def test_backfill_stopped_inside_a_term_starts_that_term_again(monkeypatch):
    from apps.makerspaces import membership_renewal_credit as service
    space, _, term, credits, _ = _legacy_renewal()
    backfill = import_module("apps.makerspaces.migrations.0169_backfill_renewal_credit").backfill
    link = service._link

    def stopped(*args):
        link(*args)
        raise RuntimeError("stopped")

    with monkeypatch.context() as patch:
        patch.setattr(service, "_link", stopped)
        with pytest.raises(RuntimeError, match="stopped"):
            backfill(apps, SimpleNamespace(connection=connection))
    assert not VolunteerCredit.objects.filter(applied_renewal_term=term).exists()
    backfill(apps, SimpleNamespace(connection=connection))
    assert VolunteerCredit.objects.filter(applied_renewal_term=term).count() == len(credits)
    assert AuditLog.objects.filter(makerspace=space, action="membership.volunteer_credit_renewal_linked").count() == len(credits)


@pytest.mark.parametrize("record_coverage", [False, True])
def test_backfill_revisits_a_cancellation_the_previous_release_only_audited(record_coverage):
    space, staff, term, credits, _ = _legacy_renewal(record_coverage=record_coverage)
    term.status = "cancelled"
    term.renewal_covered_at = None
    term.save(update_fields=["status", "renewal_covered_at"])
    audit.record(staff, "membership.volunteer_credit_restore_unlinked", makerspace=space, target=term)
    audit.record(staff, "membership.covered_renewal_cancelled", makerspace=space, target=term)
    backfill = import_module("apps.makerspaces.migrations.0169_backfill_renewal_credit").backfill
    for _ in range(2):
        backfill(apps, SimpleNamespace(connection=connection))

    restored = list(VolunteerCredit.objects.filter(split_from__in=credits).order_by("split_from_id").values_list(
        "split_from_id", "amount", "currency",
    ))
    term.refresh_from_db()
    if record_coverage:
        assert restored == [(credit.pk, credit.applied_amount, credit.currency) for credit in credits]
        assert term.renewal_credit_review_at is None
    else:
        assert restored == []
        assert term.renewal_credit_review_at is not None
        assert AuditLog.objects.filter(makerspace=space, target_type="makerspaces.membershipterm", target_id=str(term.pk),
                                       action="membership.renewal_credit_review_opened").count() == 1
