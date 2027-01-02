"""Shared helpers for the D15 payments notice proofs (one test per catalogue event key)."""

import pytest

from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import MakerspaceMembership
from tests.return_helpers import make_member

LEDGER_SOURCE = "payments.l5"
CASE_SOURCE = "payments.refund_case"


@pytest.fixture(autouse=True)
def inline_notices(settings, monkeypatch):
    """Fan out inline (no worker) and never hand an envelope to a transport: rows are the oracle."""
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda envelope_id: None)


def envelopes(space, event):
    """Every envelope for one event key in one space, as (recipient, audience, source kind, source id)."""
    return list(NotificationEnvelope.objects.filter(makerspace=space, event=event).order_by("recipient_id")
                .values_list("recipient_id", "audience", "source_kind", "source_id"))


def staff_rows(source_kind, row, *users):
    return [(user.pk, "staff", source_kind, str(row.pk)) for user in sorted(users, key=lambda u: u.pk)]


def member_rows(source_kind, row, user):
    return [(user.pk, "requester", source_kind, str(row.pk))]


def second_staff(space, slug):
    """A second finance-capable staff member, plus one who muted staff notices (never a recipient)."""
    second = make_member(f"{slug}-sm2", space)
    muted = make_member(f"{slug}-muted", space)
    MakerspaceMembership.all_tracks.filter(makerspace=space, user=muted).update(receives_notifications=False)
    return second
