"""Regression coverage for Events and card access findings."""

from unittest.mock import create_autospec
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.http import Http404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.events.certificates import verification
from apps.events.contributions import attendance_workflow, management_workflow
from apps.events.credentials import crypto
from apps.events.credentials.errors import CredentialKeyUnavailable
from apps.events.services_checkin_cards import candidates
from tests.events.programme.sponsors.test_live_consent import effective, setup_live


@pytest.mark.parametrize(("event_id", "card_status"), [(98, "active"), (99, "revoked")])
def test_door_cannot_use_rejected_event_card_as_a_member_card(monkeypatch, event_id, card_status):
    card = SimpleNamespace(event_id=event_id, status=card_status, person_id=21, registration_id=12)
    monkeypatch.setattr("apps.card_designs.scan.live_holder", lambda *args: ("event_card", card))
    fallback = Mock(return_value=(21, card))
    monkeypatch.setattr("apps.card_designs.scan.person_for", fallback)
    event = SimpleNamespace(pk=99, makerspace_id=7, makerspace=object())

    # A card rejected in the event-card branch must never reach the account lookup.
    with pytest.raises(NotFound) as error:
        candidates(event, "card-token", actor=object())
    assert (error.value.status_code, error.value.get_codes()) == (404, "not_found")
    fallback.assert_not_called()


def test_public_certificate_name_rechecks_publication(monkeypatch):
    fresh = SimpleNamespace(makerspace=object())
    row = SimpleNamespace(pk=31, event=object(), recipient_name="Attendee", recipient_member=None)
    certs = Mock()
    certs.filter.return_value.exists.return_value = True
    certs.filter.return_value.filter.return_value.exists.return_value = True
    policies = Mock()
    policies.filter.return_value.exists.return_value = False

    @contextmanager
    def read_boundary(*args, revalidate, **kwargs):
        revalidate(fresh)
        yield

    monkeypatch.setattr("apps.events.services_write_boundary.read_boundary", read_boundary)
    monkeypatch.setattr(verification.EventAttendanceCertificate, "objects", certs)
    monkeypatch.setattr(verification.EventCertificatePublicationPolicy, "objects", policies)
    monkeypatch.setattr(verification, "is_servable", lambda space: True)
    monkeypatch.setattr(verification, "public_display_name_for_snapshot", lambda name, member: name)
    with pytest.raises(NotFound) as error:
        verification.public_holder_name(row)
    assert (error.value.status_code, error.value.get_codes()) == (404, "not_found")
    assert verification.public_holder_name(row, public=False) == "Attendee"


def test_sponsor_consent_stops_at_new_disclosure_revision(monkeypatch):
    from apps.events.judging import sponsor_consent_workflow as consent

    ports, row, *_ = setup_live(monkeypatch)
    row.disclosure_revision = ports.sponsor.return_value.disclosure_revision
    manager = consent.ParticipantSponsorResumeConsent.objects

    def match_consent(**filters):
        return SimpleNamespace(first=lambda: row if filters.get(
            "disclosure_revision", row.disclosure_revision) == row.disclosure_revision else None)

    manager.filter.side_effect = match_consent
    effective()
    ports.sponsor.return_value = replace(ports.sponsor.return_value, disclosure_revision=2)
    with pytest.raises(Http404):
        effective()


@pytest.mark.parametrize("keys", [None, [], "not-a-key-map"])
def test_invalid_credential_key_mapping_has_typed_refusal(settings, monkeypatch, keys):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = keys
    monkeypatch.setattr(crypto, "require_admitted", create_autospec(crypto.require_admitted, return_value=None))
    with pytest.raises(CredentialKeyUnavailable) as error:
        crypto.prepare(10, 20, 1)
    assert (error.value.status_code, error.value.get_codes()) == (503, "credential_key_unavailable")


@pytest.mark.django_db
def test_occurrence_staff_only_see_their_pass_seats():
    from apps.events.models import EventOrder, EventOrderLine, EventOrderSeat
    from tests.events.collab_helpers import client_for
    from tests.events.manual_grant_fixture import create_manual_grant
    from tests.events.orders_helpers import l6_space, make_staff, verified
    from tests.events.test_series_passes import _series
    from tests.refusal_helpers_mod2b import refused

    space = l6_space("fx-pass-scope")
    manager = make_staff(space)
    series = _series(space, manager)
    first, scoped_event, *other_events = series.occurrences.order_by("pk")
    buyer = verified("fx-pass-buyer")
    order = EventOrder.objects.create(makerspace=space, series=series, kind="pass", buyer=buyer,
                                     currency="USD", status="paid", total=Decimal("20"))
    line = EventOrderLine.objects.create(order=order, kind="pass", label="Season", quantity=1,
                                         unit_amount=Decimal("20"), line_total=Decimal("20"))
    for occurrence in [first, scoped_event, *other_events]:
        EventOrderSeat.objects.create(makerspace=space, order=order, line=line, event=occurrence)

    helper = verified("fx-pass-helper")
    create_manual_grant(makerspace=space, event=scoped_event, user=helper, granted_by=manager,
                        permissions=["manage_registrations"])
    helper_client = client_for(helper)
    list_url = reverse("admin-event-orders", kwargs={"pk": scoped_event.pk})
    detail_url = reverse("admin-event-order-detail", kwargs={"pk": order.pk})

    listing = helper_client.get(list_url)
    assert listing.status_code == 200, listing.data
    assert listing.data["count"] == 1
    assert [seat["event_id"] for seat in listing.data["results"][0]["seats"]] == [scoped_event.pk]
    detail = helper_client.get(detail_url)
    assert detail.status_code == 200, detail.data
    assert [seat["event_id"] for seat in detail.data["seats"]] == [scoped_event.pk]

    # The manager reads the places of every occurrence, on the list of one event and on the order.
    manager_list = client_for(manager).get(list_url)
    assert manager_list.status_code == 200, manager_list.content
    assert len(manager_list.data["results"][0]["seats"]) == 2 + len(other_events)
    manager_detail = client_for(manager).get(detail_url)
    assert manager_detail.status_code == 200, manager_detail.content
    assert {seat["event_id"] for seat in manager_detail.data["seats"]} == {
        event.pk for event in [first, scoped_event, *other_events]
    }
    space.enabled_features.remove("events.orders")
    space.save(update_fields=["enabled_features"])
    refused(helper_client.get(detail_url), 404, "feature_disabled")


@pytest.mark.django_db
def test_shift_kind_change_requires_authority_over_existing_kind(settings):
    from tests.events.manual_grant_fixture import create_manual_grant
    from tests.events.programme.contributions.helpers import setup_shift

    space, event, _, shift, users, _, adapter = setup_shift(settings)
    create_manual_grant(makerspace=space, event=event, user=users[0], granted_by=adapter.issuer,
                        permissions=["manage_team"])
    with pytest.raises(PermissionDenied) as error:
        management_workflow.save_shift(actor=users[0], event_id=event.pk, shift_id=shift.pk, payload={
            "operation_id": uuid4(), "expected_version": shift.version, "kind": "office_hours",
        })
    assert (error.value.status_code, error.value.get_codes()) == (403, "permission_denied")
    shift.refresh_from_db()
    assert shift.kind == "volunteer"


@pytest.mark.django_db
def test_direct_adjustment_refuses_negative_minutes(settings):
    from apps.events.contributions.models import EventContributionHours, EventShiftAttendance, EventShiftSignup
    from apps.events.contributions.errors import ProgrammeError
    from tests.events.programme.contributions.helpers import setup_shift

    space, event, _, shift, users, roles, adapter = setup_shift(settings)
    signup = EventShiftSignup.objects.create(event=event, makerspace=space, shift=shift,
        assignment=roles[0], member=users[0], state="approved")
    now = timezone.now()
    EventShiftAttendance.objects.create(event=event, makerspace=space, signup=signup,
        state="checked_out", checked_in_at=now - timedelta(hours=1), checked_out_at=now)
    hours = EventContributionHours.objects.create(event=event, makerspace=space, signup=signup,
                                                   state="verified", minutes=60)
    with pytest.raises(ProgrammeError) as error:
        attendance_workflow.command(actor=adapter.issuer, event_id=event.pk, signup_id=signup.pk,
            action="adjust_hours", staff=True, payload={
                "operation_id": uuid4(), "expected_version": signup.version, "minutes": -1, "reason": "Correction",
            })
    assert (error.value.status_code, error.value.detail["code"]) == (400, "invalid_adjustment")
    hours.refresh_from_db()
    assert (hours.state, hours.minutes) == ("verified", 60)
