"""Regression coverage for applicant departure and held-deposit query growth."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts import account_deletion
from apps.accounts.account_deletion_blockers import collect
from apps.accounts.models_mfa_grace import StaffMfaGrace
from apps.audit.models import AuditLog
from apps.makerspaces.models import MembershipRequest
from tests.accounts import deletion_factories as make
from tests.accounts.test_account_deletion import actor, proven

pytestmark = pytest.mark.django_db


def test_departure_cancels_application_awaiting_payment(actor):
    space = make.space()
    application = MembershipRequest.objects.create(makerspace=space, user=actor, state="awaiting_payment")

    account_deletion.request_deletion(proven(actor))

    application.refresh_from_db()
    assert application.state == "canceled"
    assert AuditLog.objects.get(actor=actor, makerspace=space, action="membership.canceled").meta == {
        "from_state": "awaiting_payment", "to_state": "canceled",
    }


def test_held_deposit_count_does_not_query_once_per_payment():
    user, space = make.identity(), make.space()
    make.payment(user, space, subject_type="loan_deposit", status="paid_online")
    with CaptureQueriesContext(connection) as one:
        assert [(row["code"], row["count"]) for row in collect(user)] == [("deposit_held", 1)]

    for _ in range(4):
        make.payment(user, space, subject_type="loan_deposit", status="paid_online")
    with CaptureQueriesContext(connection) as five:
        assert [(row["code"], row["count"]) for row in collect(user)] == [("deposit_held", 5)]

    assert len(five) == len(one)


def test_departure_closes_and_preserves_the_used_staff_grace(actor):
    now = timezone.now()
    grace = StaffMfaGrace.objects.create(
        user=actor, source="grant", started_at=now - timedelta(days=1), ends_at=now + timedelta(days=2),
    )

    result = account_deletion.request_deletion(proven(actor))

    grace.refresh_from_db()
    assert grace.ends_at == result["deleted_at"]
