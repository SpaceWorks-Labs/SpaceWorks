"""persona-fx-events-r2 F4/F5/F6/F7/F9 against PostgreSQL: the routes, their envelopes and their audit rows.

The rules themselves are exercised database-free in `test_persona_fx_events_r2_units.py`.
"""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import collaboration_notices as notices
from apps.events.models import Event, EventCollaborator, EventSeriesCollaborator

pytestmark = pytest.mark.django_db


def _envelopes(space, event_name):
    from apps.integrations.models_contract import NotificationEnvelope
    return NotificationEnvelope.objects.filter(makerspace=space, source_kind=notices.SOURCE, event=event_name)


# --- F4: `came_via` ships on the host's registration list and guest CSV, never to the partner ---------------------

def test_came_via_names_the_partner_on_the_hosts_list_and_csv_and_the_partner_sees_nothing():
    from tests.events.collab_helpers import client_for, collaborate, make_event, make_member, make_space, make_staff
    from tests.events.test_registration_cancel_api import register
    host, partner = make_space("r2-via-host"), make_space("r2-via-partner")
    host.enabled_features = [*host.enabled_features, "events.saved_views"]
    host.save(update_fields=["enabled_features"])
    event = make_event(host, is_public=False)
    collaborate(event, partner)
    visitor, local = make_member(partner, "r2-visitor"), make_member(host, "r2-local")
    through = client_for(visitor).post(reverse("member-collaborative-event-register",
                                               kwargs={"makerspace_id": partner.pk, "pk": event.pk}), {}, format="json")
    assert through.status_code == 201, through.data
    register(event, local)
    host_staff = client_for(make_staff(host, "r2-via-hs"))

    listed = host_staff.get(reverse("admin-event-registration-list", kwargs={"pk": event.pk}))
    assert listed.status_code == 200, listed.data
    assert sorted((row["came_via"] for row in listed.data["results"]), key=str) == sorted([partner.name, None], key=str)

    export = host_staff.get(reverse("events-programme-admin-staff-list-export",
                                    kwargs={"pk": event.pk, "list_key": "guests"}))
    assert export.status_code == 200
    lines = b"".join(export.streaming_content).decode().splitlines()
    header = lines[0].split(",")
    assert "came_via" in header or any("came via" in column.lower() for column in header)
    assert any(partner.name in line for line in lines[1:])

    partner_staff = client_for(make_staff(partner, "r2-via-ps"))
    hidden = partner_staff.get(reverse("admin-event-registration-list", kwargs={"pk": event.pk}))
    assert hidden.status_code == 404  # concealment unchanged: a partner never reads the host's roster


# --- F5.3: `members` as the space default needs the membership module ---------------------------------------------

@pytest.mark.parametrize("membership, expected", [(False, 400), (True, 200)])
def test_the_default_audience_members_needs_membership(membership, expected):
    from tests.events.collab_helpers import client_for, make_staff
    from tests.events.ticketing_helpers import event_space
    space = event_space(f"r2-default-{membership}", membership=membership)
    if membership:  # membership needs member accounts
        space.enabled_modules = sorted({*space.enabled_modules, "member_accounts"})
    space.event_default_registration_audience = "accounts"
    space.save(update_fields=["enabled_modules", "event_default_registration_audience"])
    url = reverse("admin-makerspace-domain-settings", args=[space.pk, "events"])
    response = client_for(make_staff(space, "r2-default-sm")).patch(
        url, {"features": {}, "settings": {"event_default_registration_audience": "members"}}, format="json")
    assert response.status_code == expected, response.data
    space.refresh_from_db()
    assert space.event_default_registration_audience == ("members" if membership else "accounts")
    if not membership:
        assert "audience_requires_membership" in str(response.data)  # nested under `settings` by the domain route


# --- F6: partners invited at creation get the invitation notice ----------------------------------------------------

def test_partners_invited_at_creation_hear_of_it(django_capture_on_commit_callbacks):
    from tests.events.collab_helpers import client_for, make_staff
    from tests.events.ticketing_helpers import event_space
    host, partner = event_space("r2-create-host"), event_space("r2-create-partner")
    host_manager, partner_manager = make_staff(host, "r2-create-hm"), make_staff(partner, "r2-create-pm")
    starts = timezone.now() + timedelta(days=2)
    with django_capture_on_commit_callbacks(execute=True):
        response = client_for(host_manager).post(
            reverse("admin-event-list-create", kwargs={"makerspace_id": host.pk}),
            {"title": "Partnered", "starts_at": starts.isoformat(), "ends_at": (starts + timedelta(hours=2)).isoformat(),
             "collaborator_slugs": [partner.slug]}, format="json")
    assert response.status_code == 201, response.data
    row = EventCollaborator.objects.get(event_id=response.data["id"], makerspace=partner)
    invited = _envelopes(partner, notices.INVITED)
    assert set(invited.values_list("recipient_id", flat=True)) == {partner_manager.pk}
    assert set(invited.values_list("source_id", flat=True)) == {str(row.pk)}
    assert not _envelopes(host, notices.INVITED).exists()


# --- F9: only an open invitation is answered ------------------------------------------------------------------------

def test_a_declined_or_left_collaboration_cannot_be_re_accepted_without_a_new_invitation():
    from tests.events.test_persona_fx_events_collaboration_notices import _world
    _host, partner, _hm, _pm, host_client, partner_client, event = _world("r2-answer")
    host_client.put(reverse("admin-event-collaborators", args=[event.pk]), {"slugs": [partner.slug]}, format="json")
    row = EventCollaborator.objects.get(event=event, makerspace=partner)
    respond = reverse("admin-event-collaboration-respond", args=[row.pk])
    assert partner_client.post(respond, {"accept": False}, format="json").status_code == 200  # declined
    again = partner_client.post(respond, {"accept": True}, format="json")
    assert again.status_code == 409 and again.data["code"] == "collaboration_already_answered"
    row.refresh_from_db()
    assert row.status == EventCollaborator.Status.DECLINED

    EventCollaborator.objects.filter(pk=row.pk).update(status=EventCollaborator.Status.INVITED)
    assert partner_client.post(respond, {"accept": True}, format="json").status_code == 200
    assert partner_client.post(respond, {"accept": False}, format="json").status_code == 200  # left
    assert partner_client.post(respond, {"accept": True}, format="json").status_code == 409


# --- F7: series co-hosting notifies, and a series partner can leave ------------------------------------------------

def _series_world(tag):
    from tests.events.test_event_series_collaboration import client_for, make_manager, make_series, make_space
    host, partner = make_space(f"r2s-host-{tag}"), make_space(f"r2s-partner-{tag}")
    host_manager, partner_manager = make_manager(host, f"r2s-hm-{tag}"), make_manager(partner, f"r2s-pm-{tag}")
    series, occurrences = make_series(host, host_manager)
    return host, partner, host_manager, partner_manager, client_for(host_manager), client_for(partner_manager), \
        series, occurrences


def test_a_series_invite_reaches_the_partner_and_a_leave_reaches_the_host():
    host, partner, host_manager, partner_manager, host_client, partner_client, series, occurrences = _series_world("leave")
    invited = host_client.put(reverse("admin-event-series-collaborators", args=[series.pk]),
                              {"slugs": [partner.slug]}, format="json")
    assert invited.status_code == 200, invited.data
    assert set(_envelopes(partner, notices.INVITED).values_list("recipient_id", flat=True)) == {partner_manager.pk}
    row = EventSeriesCollaborator.objects.get(series=series, makerspace=partner)
    respond = reverse("admin-event-series-collaboration-respond", args=[row.pk])
    assert partner_client.post(respond, {"accept": True}, format="json").status_code == 200
    assert set(_envelopes(host, notices.ACCEPTED).values_list("recipient_id", flat=True)) == {host_manager.pk}
    assert EventCollaborator.objects.filter(source_series_collaboration=row).count() == len(occurrences)

    left = partner_client.post(respond, {"accept": False}, format="json")
    assert left.status_code == 200, left.data
    assert set(_envelopes(host, notices.LEFT).values_list("recipient_id", flat=True)) == {host_manager.pk}
    assert not _envelopes(host, notices.DECLINED).exists()
    # Occurrences stop admitting through the partner, and the leave is audited as such.
    assert not EventCollaborator.objects.filter(source_series_collaboration=row).exists()
    # r3 F4: a leave has its own action, so the audit screen never reads it as a refusal.
    audit = AuditLog.objects.filter(action="event.series_collaboration_left", makerspace=partner).latest("pk")
    assert audit.meta == {"series_id": series.pk, "left": True}
    assert not AuditLog.objects.filter(action="event.series_collaboration_declined", makerspace=partner).exists()
    assert partner_client.post(respond, {"accept": True}, format="json").status_code == 409


def test_declining_an_open_series_invitation_is_still_audited_as_declined():
    _host, partner, _hm, _pm, host_client, partner_client, series, _occ = _series_world("decline")
    host_client.put(reverse("admin-event-series-collaborators", args=[series.pk]), {"slugs": [partner.slug]},
                    format="json")
    row = EventSeriesCollaborator.objects.get(series=series, makerspace=partner)
    declined = partner_client.post(reverse("admin-event-series-collaboration-respond", args=[row.pk]),
                                   {"accept": False}, format="json")
    assert declined.status_code == 200, declined.data
    audit = AuditLog.objects.get(action="event.series_collaboration_declined", makerspace=partner)
    assert audit.meta == {"series_id": series.pk, "left": False}
    assert not AuditLog.objects.filter(action="event.series_collaboration_left").exists()


def test_removing_a_series_partner_tells_the_partner():
    _host, partner, _hm, partner_manager, host_client, _pc, series, _occ = _series_world("remove")
    host_client.put(reverse("admin-event-series-collaborators", args=[series.pk]), {"slugs": [partner.slug]},
                    format="json")
    row = EventSeriesCollaborator.objects.get(series=series, makerspace=partner)
    removed = host_client.post(reverse("admin-event-series-collaboration-remove", args=[row.pk]), {}, format="json")
    assert removed.status_code == 204
    assert set(_envelopes(partner, notices.REMOVED).values_list("recipient_id", flat=True)) == {partner_manager.pk}
    assert not Event.objects.filter(series=series, collaborators__makerspace=partner).exists()
