"""EVT-GAP-B2 states cells for event setup routes: the audience organizations PUT, the bulk invite POST, the speaker
assign POST, each on a PUBLISHED, a COMPLETED and a CANCELLED event (decisions 1123, 1150, 1172).

Contract:
* audience organizations (`services_audience_organizations`): only a draft or published event takes the set; a completed or a
  cancelled one answers 409 `invalid_transition` "Terminal events cannot be updated." and changes nothing;
* bulk invites (`services_bulk_invites`): an allowlist-only invitation (`send_email` false) is accepted on every state
  (201 `{"created": 1}`), but a MAILED invitation needs an event a recipient can open, so a completed or cancelled event answers
  400 on `send_email` and creates no invite and no mail;
* speaker assign (`speakers.assign_speaker`): reads the speaker and the editor's authority, never `Event.status`, so every
  state links the speaker (201).
"""
from unittest.mock import Mock

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.audience_models import EventAudienceOrganization
from apps.events.models import Event
from apps.events.speaker_identity_models import EventSpeaker
from apps.integrations.models import EmailLog
from tests.events.collab_helpers import client_for
from tests.events.lane_d_helpers import fixture
from tests.events.staff_grant_helpers import grant_fixture
from tests.events.test_event_partners_audience import audience_event, audience_url, org

pytestmark = pytest.mark.django_db
STATES = ["published", "completed", "cancelled"]


@pytest.mark.parametrize("status", STATES)
def test_audience_organizations_are_replaced_only_while_the_event_is_not_terminal(status):
    _host, staff, event = audience_event()
    Event.objects.filter(pk=event.pk).update(status=status)
    target = org("evtb2-aud-" + status, is_discoverable=True)
    response = client_for(staff).put(audience_url(event), {"organization_ids": [target.pk]}, format="json")
    if status == "published":
        assert response.status_code == 200, response.data
        assert list(EventAudienceOrganization.objects.values_list("organization_id", flat=True)) == [target.pk]
    else:
        assert (response.status_code, response.data["code"], str(response.data["detail"])) == (
            409, "invalid_transition", "Terminal events cannot be updated."), response.data
        assert not EventAudienceOrganization.objects.exists()
        assert not AuditLog.objects.filter(action="event.audience_organizations_updated").exists()


@pytest.mark.parametrize("status", STATES)
def test_bulk_invites_allowlist_applies_and_mail_needs_an_open_event(monkeypatch, status):
    _space, actor, user, event, _ = fixture(monkeypatch)
    Event.objects.filter(pk=event.pk).update(status=status)
    enqueue = Mock()
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", enqueue)
    url = reverse("admin-event-bulk-invites", args=[event.pk])
    mailed = client_for(actor).post(url, {"emails": [user.email], "send_email": True}, format="json")
    if status == "published":
        assert mailed.status_code == 201, mailed.data
        event.invites.all().delete()
    else:
        assert mailed.status_code == 400 and "send_email" in mailed.data, mailed.data
        assert not event.invites.exists() and not EmailLog.objects.filter(source_kind="event_invitation").exists()
        enqueue.assert_not_called()
    listed = client_for(actor).post(url, {"emails": [user.email], "send_email": False}, format="json")
    assert listed.status_code == 201 and listed.data == {"created": 1}, listed.data
    assert event.invites.count() == 1


@pytest.mark.parametrize("status", STATES)
def test_a_speaker_is_assigned_in_every_event_state(status):
    space, manager, member, event, _grant = grant_fixture(slug="evtb2-speaker-" + status)
    Event.objects.filter(pk=event.pk).update(status=status)
    response = client_for(manager).post(reverse("admin-event-speakers", args=[event.pk]), {"user_id": member.pk}, format="json")
    assert response.status_code == 201, response.data
    row = EventSpeaker.objects.get(event=event)
    assert row.user_id == member.pk
    assert AuditLog.objects.filter(makerspace=space, action="event.speaker_assigned").count() == 1


@pytest.mark.parametrize("status", STATES)
def test_badge_template_and_pdf_apply_unless_the_event_is_cancelled(monkeypatch, status):
    from apps.events.models import EventRegistration
    from tests.events.ticketing_helpers import account
    space, manager, _user, event, _grant = grant_fixture(slug="evtb2-badges-" + status)
    registration = EventRegistration.objects.create(event=event, member=account("evtb2-badge"), name="Safe name")
    Event.objects.filter(pk=event.pk).update(status=status)
    rendered = []
    monkeypatch.setattr("apps.events.views_badges.render_badges_pdf", lambda template, snapshots, **kw: rendered.extend(snapshots) or b"%PDF-1.4")
    client = client_for(manager)
    saved = client.put(reverse("admin-event-badge-template", args=[event.pk]), {"fields": ["name"]}, format="json")
    printed = client.post(reverse("admin-event-badges-pdf", args=[event.pk]), {"registration_ids": [registration.pk]}, format="json")
    if status == "cancelled":
        assert (saved.status_code, saved.data["code"], str(saved.data["detail"])) == (
            409, "invalid_transition", "Cancelled events cannot change badge templates."), saved.data
        assert (printed.status_code, printed.data["code"], str(printed.data["detail"])) == (
            409, "invalid_transition", "Badges require a published or completed event."), printed.data
        assert rendered == [] and not AuditLog.objects.filter(action="event.badge_template_updated").exists()
    else:
        assert saved.status_code == 200, saved.data
        assert printed.status_code == 200 and printed.content == b"%PDF-1.4", printed.content
        assert rendered[0].fields[0] == ("Name", "Safe name")
        assert AuditLog.objects.filter(makerspace=space, action="event.badge_template_updated").count() == 1
