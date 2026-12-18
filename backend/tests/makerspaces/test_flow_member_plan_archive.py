"""FLOW-MEMBER: archiving or deactivating a plan must not strand an in-flight renewal or admission.

Archive leaves the public listing, the join form and STAFF-opened terms (views_membership_plan_archive), but a
member who already paid for the next term, or an applicant who already chose and paid for the plan, keeps it.
"""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.makerspaces.membership_plan_services import create_term, run_membership_renewals
from apps.makerspaces.models import MakerspaceMembership, MakerspaceRole, MembershipRequest, MembershipTerm
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_renewal_automation import renewal_setup  # noqa: F401
from tests.return_helpers import make_user, settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def test_paid_renewal_still_opens_after_plan_archived(renewal_setup):  # noqa: F811
    _, manager, _, plan, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    run_membership_renewals(now=now)
    term.refresh_from_db()
    mark_offline(term.renewal_payment, manager, settlement_details())
    plan.archived_at = timezone.now()
    plan.save(update_fields=["archived_at"])
    counts = run_membership_renewals(now=now)
    assert counts["opened"] == 1 and counts["failed"] == 0
    assert MembershipTerm.objects.filter(renewed_from=term).exists()


def test_staff_cannot_open_a_new_term_on_an_archived_plan(renewal_setup):  # noqa: F811
    _, manager, _, plan, _ = renewal_setup
    other = MakerspaceMembership.objects.create(
        makerspace=plan.makerspace, user=make_user("flow-other", access_status="active"),
        assigned_role=MakerspaceRole.objects.get(makerspace=plan.makerspace, slug="member"),
        role="custom", status="active")
    plan.archived_at = timezone.now()
    plan.save(update_fields=["archived_at"])
    with pytest.raises(ValidationError):
        create_term(manager, other, plan)


@pytest.mark.parametrize("field", ["archived_at", "is_active"])
def test_admitted_applicant_keeps_the_plan_they_chose(renewal_setup, field):  # noqa: F811
    _, manager, _, plan, _ = renewal_setup
    space = plan.makerspace
    user = make_user("flow-applicant", access_status="active")
    role = MakerspaceRole.objects.get(makerspace=space, slug="member")
    membership = MakerspaceMembership.objects.create(
        makerspace=space, user=user, assigned_role=role, role="custom", status="active")
    request = MembershipRequest.objects.create(
        makerspace=space, user=user, kind="request", state="requested", requested_by=manager,
        assigned_role=role, admission_managed=True, selected_plan=plan)
    setattr(plan, field, timezone.now() if field == "archived_at" else False)
    plan.save(update_fields=[field])
    term = create_term(manager, membership, plan, admission_request=request)
    assert term.plan_id == plan.pk


def test_paid_renewal_opens_after_plan_deactivated(renewal_setup):  # noqa: F811
    # Decision 1128: a renewal already paid is honoured even when the plan was set is_active=False.
    _, manager, _, plan, term = renewal_setup
    now = term.ends_at - timedelta(days=7)
    run_membership_renewals(now=now)
    term.refresh_from_db()
    mark_offline(term.renewal_payment, manager, settlement_details())
    plan.is_active = False
    plan.save(update_fields=["is_active"])
    counts = run_membership_renewals(now=now)
    assert counts["opened"] == 1 and counts["failed"] == 0
    assert MembershipTerm.objects.filter(renewed_from=term).exists()


def test_deactivated_plan_raises_no_new_renewal_charge(renewal_setup):  # noqa: F811
    from apps.payments.models import Payment
    _, _, _, plan, term = renewal_setup
    plan.is_active = False
    plan.save(update_fields=["is_active"])
    run_membership_renewals(now=term.ends_at - timedelta(days=7))
    assert not Payment.objects.filter(subject_type="membership_term", subject_id=term.pk).exists()


def _default_plan_fee(plan, currency="usd"):
    from decimal import Decimal
    from apps.makerspaces.models import MakerspaceMembershipSettings
    return MakerspaceMembershipSettings.objects.update_or_create(
        makerspace=plan.makerspace, defaults={"configured": True, "default_plan": plan,
                                              "joining_fee": Decimal("5.00"), "joining_fee_currency": currency})[0]


def test_currency_edit_of_default_plan_refused_with_typed_400(renewal_setup):  # noqa: F811
    from django.urls import reverse
    from tests.return_helpers import authenticated_client
    _, manager, _, plan, _ = renewal_setup
    _default_plan_fee(plan)
    response = authenticated_client(manager.user if hasattr(manager, "user") else manager).patch(
        reverse("admin-membership-plan-detail", args=[plan.pk]), {"currency": "EUR"}, format="json")
    assert response.status_code == 400, response.data
    assert response.data["currency"][0].code == "plan_currency_mismatch"
    plan.refresh_from_db()
    assert plan.currency == "usd"


def test_currency_edit_allowed_when_not_default_or_matching(renewal_setup):  # noqa: F811
    from django.urls import reverse
    from tests.return_helpers import authenticated_client
    _, manager, _, plan, _ = renewal_setup
    client = authenticated_client(manager.user if hasattr(manager, "user") else manager)
    url = reverse("admin-membership-plan-detail", args=[plan.pk])
    assert client.patch(url, {"currency": "EUR"}, format="json").status_code == 200  # not the default plan
    _default_plan_fee(plan, currency="eur")
    assert client.patch(url, {"currency": "EUR"}, format="json").status_code == 200  # matching fee currency
