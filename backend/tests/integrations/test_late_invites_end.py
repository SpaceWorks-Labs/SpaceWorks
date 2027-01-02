"""An invite that waited is not sent for something that is over (database-free)."""
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.events import invites as event_invites
from apps.events import orders_attendees, orders_money_back, services_bulk_invites, services_write_boundary
from apps.events.models import Event, EventInvite, EventOrderSeat
from apps.id_programmes import invites
from apps.id_programmes.models import IdProgrammeCard
from apps.integrations import delivery_content, document_email_dispatch, notification_direct_mail
from apps.integrations import notification_links, notification_resolution, notification_sources
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces.models import Makerspace
from apps.operations import notifications_p2 as operations_p2
from apps.payments import document_delivery, notifications_p2

DAY = timedelta(days=1)


class _Query(SimpleNamespace):
    def filter(self, *args, **kwargs):
        return self

    def select_related(self, *args):
        return self

    def values_list(self, *args, **kwargs):
        return _Query(row=1)

    def exists(self):
        return True

    def first(self):
        return self.row


def _ticket(monkeypatch, *, status="published", ends=DAY, paid_back=False):
    revision = "a" * 64
    digest = orders_attendees.token_digest(orders_attendees.invite_token(5, revision))
    seat = SimpleNamespace(pk=5, claim_token_digest=digest, attendee_email="a@example.org")
    event = SimpleNamespace(pk=1, status=status, ends_at=timezone.now() + ends, title="Night")

    @contextmanager
    def boundary(*args, **kwargs):
        yield event

    monkeypatch.setattr(EventOrderSeat, "objects", _Query(row=seat))
    monkeypatch.setattr(services_write_boundary, "read_boundary", boundary)
    monkeypatch.setattr(orders_money_back, "money_back", lambda seat, **kwargs: paid_back)
    monkeypatch.setattr(orders_attendees, "_invite_body", lambda *args: "body")
    monkeypatch.setattr(delivery_content, "render", lambda *args, **kwargs: None)
    log = SimpleNamespace(source_id=5, makerspace_id=2, to_email="a@example.org",
                          source_metadata={"revision": revision, "digest": digest})
    return orders_attendees.prepare_invite(log)


@pytest.mark.parametrize("state,sent", [
    ({}, True), ({"status": Event.Status.CANCELLED}, False), ({"status": Event.Status.COMPLETED}, False),
    ({"ends": -DAY}, False), ({"paid_back": True}, False),
])
def test_a_ticket_claim_stops_when_the_event_or_the_place_is_over(monkeypatch, state, sent):
    assert _ticket(monkeypatch, **state) is sent


@pytest.mark.parametrize("expires,mode,until,sent", [
    (None, "none", None, True), (DAY, "none", None, True), (-DAY, "none", None, False),
    (None, "fixed_date", -DAY, False), (None, "fixed_date", DAY, True),
])
def test_a_card_invite_stops_when_the_card_is_over(monkeypatch, expires, mode, until, sent):
    from apps.card_designs import switches
    from apps.makerspaces import servability
    programme = SimpleNamespace(makerspace=None, validity_mode=mode,
                                valid_until=timezone.localdate() + until if until else None)
    programme.makerspace = SimpleNamespace(timezone="UTC")
    card = SimpleNamespace(programme=programme, status="pending",
                           expires_at=timezone.now() + expires if expires else None)
    monkeypatch.setattr(IdProgrammeCard, "objects", _Query(row=card))
    monkeypatch.setattr(servability, "is_servable", lambda space, **_more: True)
    monkeypatch.setattr(switches, "programmes_on", lambda space: True)
    log = SimpleNamespace(source_id=3, makerspace_id=2, text_body="held copy", source_metadata={"card_id": 4})
    assert invites._may_send(log) is sent


def _at(*parts):
    return datetime(*parts, tzinfo=dt_timezone.utc)


@pytest.mark.parametrize("zone,now,last_day,status,over", [
    ("Asia/Kolkata", _at(2026, 12, 31, 20), date(2026, 12, 31), "pending", True),  # already 1 January there
    ("America/Los_Angeles", _at(2026, 12, 31, 3), date(2026, 12, 30), "pending", False),  # still the 30th there
    ("UTC", _at(2026, 12, 31, 12), date(9999, 12, 31), "pending", False),
    ("UTC", _at(2026, 12, 31, 12), date(2026, 1, 1), "approved", False),  # approved without an expiry: still valid
])
def test_the_last_day_of_a_waiting_card_is_the_spaces_day(monkeypatch, zone, now, last_day, status, over):
    monkeypatch.setattr(timezone, "now", lambda: now)
    programme = SimpleNamespace(makerspace=SimpleNamespace(timezone=zone), validity_mode="fixed_date",
                                valid_until=last_day)
    assert invites._over(SimpleNamespace(programme=programme, expires_at=None, status=status)) is over


@pytest.mark.parametrize("cutoff,written,sent", [
    (None, -DAY, True), (DAY, -DAY, True), (-DAY, -2 * DAY, False),
    (-2 * DAY, -DAY, True),  # written after registration had closed: nothing changed while it waited
])
def test_an_event_invitation_stops_when_registration_closed_while_it_waited(monkeypatch, cutoff, written, sent):
    now = timezone.now()
    space = Makerspace(slug="lab")
    event = SimpleNamespace(makerspace=space, makerspace_id=1, title="Talk", public_token="tok", is_public=True,
                            page_state=Event.PageState.LIVE, status=Event.Status.PUBLISHED, ends_at=now + 3 * DAY,
                            registration_cutoff_at=now + cutoff if cutoff else None,
                            registration_cutoff_lead_minutes=None)
    invite = SimpleNamespace(event=event, makerspace_id=1, revoked_at=None, uses=0, max_uses=1, expires_at=None,
                             email_digest=services_bulk_invites.code_digest("a@example.org", "email"))
    monkeypatch.setattr(EventInvite, "objects", _Query(row=invite))
    monkeypatch.setattr(User, "objects", _Query(row=None))
    monkeypatch.setattr(services_bulk_invites.event_authority, "require", lambda *args: None)
    monkeypatch.setattr(event_invites, "require_feature", lambda *args: None)
    monkeypatch.setattr(services_bulk_invites, "render", lambda *args, **kwargs: None)
    log = SimpleNamespace(source_id=1, makerspace_id=1, to_email="a@example.org", source_metadata={},
                          created_at=now + written)
    assert services_bulk_invites.prepare_invitation(log) is sent


@pytest.mark.parametrize("kind,status,age,sent", [
    ("bill", "pending", 2 * DAY, True), ("bill", "waived", 2 * DAY, False), ("bill", "paid_online", 2 * DAY, False),
    ("bill", "paid_offline", timedelta(hours=1), True), ("receipt", "paid_offline", 2 * DAY, True),
    ("bill", "canceled", 2 * DAY, False), ("bill", "canceled", timedelta(hours=1), False),
    ("receipt", "canceled", 2 * DAY, True), ("credit_note", "canceled", 2 * DAY, True),
])
def test_a_late_bill_is_not_sent_for_a_settled_charge(monkeypatch, kind, status, age, sent):
    document = SimpleNamespace(kind=kind, payment=SimpleNamespace(
        status=status, member=SimpleNamespace(email="a@example.org")))
    monkeypatch.setattr(document_email_dispatch, "allow_document_attempt", lambda log: True)
    monkeypatch.setattr(document_delivery, "authorized_document", lambda *args, **kwargs: document)
    monkeypatch.setattr(notifications_p2, "document_body", lambda row: {"subject": "s", "text": "t"})
    monkeypatch.setattr(delivery_content, "render", lambda *args, **kwargs: None)
    log = SimpleNamespace(source_id="4", makerspace_id=2, recipient_id=9, event="document_issued",
                          source_metadata={"document": {"document_id": 4, "kind": kind}},
                          created_at=timezone.now() - age)
    assert document_delivery.prepare_document_email(log) is sent


@pytest.mark.parametrize("status,age,sent", [
    ("pending", 2 * DAY, True), ("waived", 2 * DAY, False), ("canceled", timedelta(hours=1), False),
])
def test_a_bill_mail_of_an_envelope_is_checked_right_before_it_goes(monkeypatch, status, age, sent):
    document = SimpleNamespace(kind="bill", payment=SimpleNamespace(status=status))
    envelope = SimpleNamespace(
        source_id=4, source_kind="payments.document", event="document_issued", recipient_id=9, makerspace=None,
        recipient=SimpleNamespace(email="a@example.org", refresh_from_db=lambda: None))
    monkeypatch.setattr(document_email_dispatch, "allow_document_attempt", lambda log: True)
    monkeypatch.setattr(NotificationEnvelope, "objects", _Query(row=envelope))
    monkeypatch.setattr(notification_resolution, "eligible", lambda row: True)
    monkeypatch.setattr(operations_p2, "scoped", lambda *args, **kwargs: _Query(row=document))
    monkeypatch.setattr(notification_sources, "render", lambda row: {"subject": "s", "text": "t"})
    monkeypatch.setattr(notification_links, "external_links", lambda space, content: content)
    monkeypatch.setattr(document_delivery, "attachment_references", lambda row: ())
    monkeypatch.setattr(delivery_content, "render", lambda *args, **kwargs: None)
    log = SimpleNamespace(source_id=4, makerspace_id=2, recipient_id=9, event="document_issued", to_email="",
                          source_metadata={}, created_at=timezone.now() - age)
    assert notification_direct_mail.prepare(log) is sent


@pytest.mark.parametrize("kind,status,age,sent", [
    ("bill", "pending", 2 * DAY, True), ("bill", "canceled", timedelta(hours=1), False),
    ("bill", "paid_online", 2 * DAY, False), ("bill", "paid_online", timedelta(hours=1), True),
    ("credit_note", "canceled", 2 * DAY, True),
])
def test_a_bill_that_goes_through_its_envelope_follows_the_same_rule(monkeypatch, kind, status, age, sent):
    from apps.makerspaces import platform

    issued = timezone.now() - 3 * DAY
    document = SimpleNamespace(pk=4, kind=kind, issued_at=issued, makerspace=None,
                               payment=SimpleNamespace(status=status, member_id=9))
    monkeypatch.setattr(notifications_p2, "scoped", lambda *args, **kwargs: _Query(row=document))
    monkeypatch.setattr(platform, "feature_enabled", lambda *args: True)
    envelope = SimpleNamespace(source_id=4, makerspace_id=2, recipient_id=9, audience="requester",
                               event="document_issued", revision=notifications_p2.revision(4, issued),
                               created_at=timezone.now() - age)
    assert notifications_p2.document_eligible(envelope) is sent
