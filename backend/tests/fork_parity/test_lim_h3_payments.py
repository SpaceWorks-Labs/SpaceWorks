from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.models import MembershipPlan, MembershipTerm
from apps.payments.models import Payment
from tests.payments.account_helpers import make_payer
from tests.payments.membership_rows import community_membership
from tests.return_helpers import authenticated_client, make_space


pytestmark = pytest.mark.django_db


def test_history_pages_stable_ties_and_keeps_legacy_and_owner_contracts():
    space = make_space("h3-payment-pages")
    owner = make_payer("h3-payment-owner", space)
    other = make_payer("h3-payment-other", space)
    memberships = {user.pk: community_membership(space, user).pk for user in (owner, other)}
    now = timezone.now()
    history = Payment.objects.bulk_create([
        Payment(makerspace=space, member=user, created_by=user, subject_type=Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
                subject_id=memberships[user.pk], amount=Decimal("10"), currency="usd",
                status=Payment.Status.CANCELED, due_at=now)
        for user in [owner] * 25 + [other]
    ])
    client = authenticated_client(owner)
    url = reverse("member-payment-history", args=[space.pk])
    first, second = [client.get(url, {"page": i}) for i in (1, 2)]
    for response in (first, second):
        assert (response.status_code, response.data.get("code"), response.data["count"]) == (200, None, 25)
    assert [row["id"] for row in first.data["results"]] == [row.pk for row in history[:24]]
    assert [row["id"] for row in second.data["results"]] == [history[24].pk]
    assert first.data["next"].endswith("?page=2") and second.data["next"] is None
    invalid = client.get(url, {"page": 3})
    assert (invalid.status_code, invalid.data["code"]) == (404, "not_found")
    legacy = client.get(url)
    assert legacy.status_code == 200
    assert [row["id"] for row in legacy.data] == [row.pk for row in history[:25]]


def test_renewal_renders_local_heading_with_original_plan_name(monkeypatch):
    space = make_space("h3-renewal-label")
    owner = make_payer("h3-renewal-payer", space)
    membership = community_membership(space, owner)
    plan = MembershipPlan.objects.create(makerspace=space, name="Current plan", interval="monthly")
    now = timezone.now()
    term = MembershipTerm.objects.create(membership=membership, plan=plan, starts_at=now, ends_at=now + timedelta(days=30))
    payment = Payment.objects.create(makerspace=space, member=owner, created_by=owner,
        subject_type=Payment.SubjectType.MEMBERSHIP_TERM, subject_id=term.pk, amount=Decimal("10"), currency="usd",
        subject_label="Membership renewal: Original plan", provider=Payment.Provider.UNCLAIMED)
    monkeypatch.setattr("apps.payments.subjects.gettext", lambda msg: {
        "Membership renewal: {plan}": "Renouvellement : {plan}", "Membership renewal": "Renouvellement",
    }.get(msg, msg))
    result = authenticated_client(owner).get(reverse("member-payment-history", args=[space.pk]))
    assert result.status_code == 200
    assert [(row["id"], row["subject_label"]) for row in result.data] == [(payment.pk, "Renouvellement : Original plan")]
    payment.refresh_from_db()
    assert payment.subject_label == "Membership renewal: Original plan"
