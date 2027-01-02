"""backend-B09-r3 F1: claims, payouts and registration charges of another unit are not in an event's linked finance
(PostgreSQL)."""
from decimal import Decimal
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.accounts import reauthentication
from apps.event_reimbursements import claim_workflow
from apps.payments.models import Payment
from tests.accounts.test_reauthentication import PASSWORD, request as session_request

from .helpers import decision_data, submitted
from .test_unit_scope_b22 import scoped  # noqa: F401  (fixture: a finance manager limited to one unit)

pytestmark = pytest.mark.django_db(transaction=True)


def _sections(world, scoped):  # noqa: F811
    session = session_request(scoped.reader)
    reauthentication.verify(session, password=PASSWORD)
    scoped.client.force_authenticate(scoped.reader, token=session.auth)
    url = reverse("finance-event-linked", kwargs={"makerspace_id": world.space.pk, "event_id": world.event.pk})
    return scoped.client.get(url).json()["sections"]


def test_another_units_money_is_not_in_the_linked_finance(world, scoped, monkeypatch):  # noqa: F811
    claim, _, line_id = submitted(world, monkeypatch)
    claim_workflow.decide(request=world.finance, event_id=world.event.pk, claim_id=claim.pk,
                          data=decision_data(world, claim, line_id, 6000, outcome="partially_approved"))
    Payment.objects.create(makerspace=world.space, member=world.owner, subject_type="event_registration",
                           subject_id=claim.award.request.registration_id, amount=Decimal("75.00"), currency="inr",
                           event_id_snapshot=world.event.pk, created_by=world.finance.user)

    hidden = _sections(world, scoped)
    assert "venue_fee" not in hidden and "booking_room_charge" not in hidden
    assert not hidden["registration_charges"]["currencies"]
    assert not hidden["reimbursements"]["currencies"] and not hidden["payouts"]["currencies"]

    scoped.admit(world.owner)
    shown = _sections(world, scoped)
    assert Decimal(shown["registration_charges"]["currencies"][0]["owed"]) == Decimal("75")
    assert Decimal(shown["reimbursements"]["currencies"][0]["approved"]) == Decimal("60")
    assert Decimal(shown["payouts"]["currencies"][0]["approved"]) == Decimal("60")
