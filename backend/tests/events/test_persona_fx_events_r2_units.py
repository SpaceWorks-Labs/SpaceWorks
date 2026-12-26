"""persona-fx-events-r2 F5/F6/F7/F8/F9, database-free: the rules behind the round-2 fixes.

The ORM, the outbox and the module switches are replaced, so the arithmetic and the guards run with plain
values. The PostgreSQL side (routes, envelopes, audit rows) is in `test_persona_fx_events_r2_db.py`.
"""

from contextlib import nullcontext
from datetime import datetime, timedelta, timezone as tz
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

import pytest
from rest_framework import serializers

from apps.events import collaboration_notices as notices
from apps.events.collaborator_services import require_answerable
from apps.events.programme.commands import ProgrammeConflict


# --- F9: only an open invitation is answered; leaving is accept:false on an accepted row -----------------------

@pytest.mark.parametrize("status, accept", [("invited", True), ("invited", False), ("accepted", False)])
def test_an_open_invitation_or_leaving_is_answerable(status, accept):
    require_answerable(status, accept)


@pytest.mark.parametrize("status, accept", [("declined", True), ("declined", False), ("accepted", True)])
def test_any_other_answer_is_a_typed_409(status, accept):
    with pytest.raises(ProgrammeConflict) as caught:
        require_answerable(status, accept)
    assert caught.value.status_code == 409
    assert caught.value.detail["code"] == "collaboration_already_answered"


# --- F8: the ticket share records the policy percentage -----------------------------------------------------

@pytest.mark.parametrize("hours, band, due", [(72, "full", "20.00"), (30, "partial", "8.00"), (1, "none", "0.00")])
def test_policy_share_records_the_partial_percent_on_every_band(hours, band, due):
    from apps.events import orders_refunds
    starts = datetime(2027, 3, 2, 18, tzinfo=tz.utc)
    policy = SimpleNamespace(full_before_minutes=48 * 60, partial_before_minutes=24 * 60, partial_percent=40,
                             cancellation_fee=Decimal("0"))
    order = SimpleNamespace(event=SimpleNamespace(starts_at=starts), currency="usd", makerspace=SimpleNamespace())
    with (mock.patch("apps.payments.refund_policy.area_policy", return_value=policy),
          mock.patch("apps.payments.refund_policy._space_currency", return_value="usd"),
          mock.patch("apps.events.orders_settlement.order_payment", return_value=object())):
        amount, facts = orders_refunds.policy_share(order, Decimal("20.00"), cancelled_at=starts - timedelta(hours=hours))
    assert amount == Decimal(due)
    assert facts["band"] == band and facts["partial_percent"] == 40


# --- F5.3: `members` as the space default needs the membership module ----------------------------------------

def _validate(audience, *, membership, previous=None):
    from apps.admin_api.serializers_makerspace_mutations import MakerspaceMutationMixin
    with mock.patch("apps.makerspaces.platform.module_enabled", return_value=membership):
        MakerspaceMutationMixin()._validate_event_default(
            SimpleNamespace(), {"event_default_registration_audience": audience}, previous=previous)


def test_members_default_is_refused_while_membership_is_off():
    with pytest.raises(serializers.ValidationError) as caught:
        _validate("members", membership=False, previous="accounts")
    assert caught.value.detail["code"] == "audience_requires_membership"
    assert "Membership is off" in str(caught.value.detail["event_default_registration_audience"][0])


def test_members_default_saves_with_membership_on_or_when_it_is_already_stored():
    _validate("members", membership=True, previous="accounts")
    _validate("members", membership=False, previous="members")  # a stored value is never refused on save
    _validate("accounts", membership=False, previous="members")


# --- F6: partners invited at creation hear of it after the commit ---------------------------------------------

def test_notify_invited_registers_one_invite_per_open_row_after_commit(monkeypatch):
    sent, hooks = [], []
    monkeypatch.setattr(notices, "collaboration_notice", lambda event, name, **kw: sent.append((event, name, kw)))
    monkeypatch.setattr("django.db.transaction.on_commit", hooks.append)
    event = SimpleNamespace(pk=9)
    rows = [SimpleNamespace(pk=1, makerspace_id=21, status="invited"),
            SimpleNamespace(pk=2, makerspace_id=22, status="accepted")]
    assert notices.notify_invited(event, rows) is rows
    assert sent == []  # nothing before the create commits
    hooks[0]()
    assert sent == [(event, notices.INVITED, {"partner_id": 21, "collaboration_id": 1})]


# --- F7: a series collaboration notice carries the series, not an event ---------------------------------------

def test_a_series_notice_names_the_series_in_its_context_and_dedup_key(monkeypatch):
    from apps.accounts.models import User
    from apps.events.models import EventSeries
    from apps.makerspaces.models import Makerspace
    host, partner = SimpleNamespace(pk=1, name="Host Lab"), SimpleNamespace(pk=2, name="Partner Lab")
    series = EventSeries(pk=4, title="Welding course")
    monkeypatch.setattr(EventSeries, "makerspace", host, raising=False)
    emitted, admitted = [], []
    monkeypatch.setattr(notices, "emit", lambda **kwargs: emitted.append(kwargs))
    monkeypatch.setattr(notices, "http_boundary_tenant_write", lambda pk: admitted.append(pk) or nullcontext())
    monkeypatch.setattr(notices, "local_link", lambda space, kind, tail="": f"/{space.pk}/{kind}/{tail}")
    users, spaces = mock.Mock(), mock.Mock()
    users.filter.return_value.order_by.return_value = [SimpleNamespace(pk=41)]
    spaces.filter.return_value.first.return_value = partner
    with (mock.patch("apps.integrations.staff_notifications.staff_user_ids_for_feature", return_value=[41]),
          mock.patch.object(User, "objects", users), mock.patch.object(Makerspace, "objects", spaces)):
        notices.send_collaboration_notice.__wrapped__(series, notices.LEFT, partner.pk, 77, "77:")
    assert len(emitted) == 1 and admitted == [host.pk]
    row = emitted[0]
    assert row["makerspace"] is host and row["context"] == {"series_id": 4, "collaboration_id": 77, "notice": notices.LEFT}
    assert row["dedup_key"].startswith(f"ev:{notices.SOURCE}:series-77:")
    assert "Welding course" in row["rendered"]()["subject"]


def test_a_series_invitation_notice_needs_the_series_invitation_still_open():
    from apps.events.models import EventSeriesCollaborator
    envelope = SimpleNamespace(audience="staff", event=notices.INVITED, source_id="5",
                               makerspace=SimpleNamespace(pk=2),
                               context={"notice": notices.INVITED, "collaboration_id": 5, "series_id": 4})
    rows = mock.Mock()
    with (mock.patch("apps.makerspaces.servability.is_servable", return_value=True),
          mock.patch("apps.makerspaces.platform.module_enabled", return_value=True),
          mock.patch.object(EventSeriesCollaborator, "objects", rows)):
        rows.filter.return_value.exists.return_value = False
        assert notices.eligible(envelope) is False
        assert rows.filter.call_args.kwargs == {"pk": 5, "makerspace_id": 2, "series_id": 4, "status": "invited"}
