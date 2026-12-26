"""persona-fx-events F13: collaboration invites, answers, leaving and removal tell the other space.

The first tests are database-free (the ORM and outbox seams are replaced); the last ones need PostgreSQL.
"""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import mock

import pytest

from apps.encryption.events_admission import issue_grant, require_grant, strict_scope
from apps.events import collaboration_notices as notices


def _space(pk, name):
    return SimpleNamespace(pk=pk, name=name)


def _send(event_name, monkeypatch):
    host, partner = _space(1, "Host Lab"), _space(2, "Partner Lab")
    event = SimpleNamespace(pk=9, title="Solder night", makerspace=host)
    emitted = []

    def emit(**kwargs):
        require_grant(tenant_id=kwargs["makerspace"].pk)  # what writing the encrypted envelope asks for
        emitted.append(kwargs)

    monkeypatch.setattr(notices, "emit", emit)
    monkeypatch.setattr(notices, "http_boundary_tenant_write", lambda pk: nullcontext(), raising=False)
    monkeypatch.setattr(notices, "local_link", lambda space, kind, tail="": f"/{space.pk}/{kind}/{tail}")
    resolved = []

    def staff_ids(space, feature, event=None, scope=None):
        resolved.append((space.pk, feature, event))
        return [41]

    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace
    users = mock.Mock()
    users.filter.return_value.order_by.return_value = [SimpleNamespace(pk=41)]
    spaces = mock.Mock()
    spaces.filter.return_value.first.return_value = partner
    with (mock.patch("apps.integrations.staff_notifications.staff_user_ids_for_feature", staff_ids),
          mock.patch.object(User, "objects", users), mock.patch.object(Makerspace, "objects", spaces)):
        notices.send_collaboration_notice.__wrapped__(event, event_name, partner.pk, 77, "77:")
    return emitted, resolved


@pytest.mark.parametrize("event_name, receiver, other", [
    (notices.INVITED, 2, "Host Lab"), (notices.REMOVED, 2, "Host Lab"),
    (notices.ACCEPTED, 1, "Partner Lab"), (notices.DECLINED, 1, "Partner Lab"), (notices.LEFT, 1, "Partner Lab"),
])
def test_each_notice_goes_to_the_other_space_as_a_staff_envelope(monkeypatch, event_name, receiver, other):
    emitted, resolved = _send(event_name, monkeypatch)
    assert resolved == [(receiver, "events", event_name)]  # the receiving space's events managers
    assert len(emitted) == 1
    row = emitted[0]
    assert row["makerspace"].pk == receiver and row["audience"] == "staff" and row["event"] == event_name
    assert row["source_kind"] == notices.SOURCE and row["source_id"] == "77"
    # Concealment: ids and the notice key only, never a person, a roster or contact data.
    assert row["context"] == {"event_id": 9, "collaboration_id": 77, "notice": event_name}
    body = row["rendered"]()
    assert other in body["subject"] and "Solder night" in body["subject"]


@pytest.mark.parametrize("event_name", notices.EVENTS)
def test_the_hosts_admission_reaches_the_receiving_space(monkeypatch, event_name):
    """An invited or removed partner is not among the event's own spaces, so its notice was refused and lost."""
    with strict_scope(fresh=True):
        issue_grant(event_ids={9}, tenant_ids={1}, account_ids=(), subject=("notice",), capabilities=("read",))
        emitted, _resolved = _send(event_name, monkeypatch)
    assert [row["makerspace"].pk for row in emitted] == [2 if event_name in notices.TO_PARTNER else 1]


def test_an_unknown_notice_sends_nothing(monkeypatch):
    emitted, resolved = _send("collaboration_poked", monkeypatch)
    assert emitted == [] and resolved == []


def test_a_notice_failure_never_fails_the_command(monkeypatch):
    def broken(target, function):
        raise RuntimeError("outbox down")
    monkeypatch.setattr(notices, "_admit", broken)
    notices.collaboration_notice(SimpleNamespace(pk=3), notices.INVITED, partner_id=2, collaboration_id=5)


def _envelope(event=notices.ACCEPTED, **overrides):
    values = dict(audience="staff", event=event, source_id="5", makerspace=_space(2, "Partner Lab"),
                  context={"notice": event, "collaboration_id": 5, "event_id": 9})
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize("envelope", [
    _envelope(audience="requester"), _envelope(event="published"),
    _envelope(context={"notice": "collaboration_declined", "collaboration_id": 5, "event_id": 9}),
    _envelope(source_id="6"),
])
def test_a_mismatched_envelope_is_not_sent(envelope):
    with (mock.patch("apps.makerspaces.servability.is_servable", return_value=True),
          mock.patch("apps.makerspaces.platform.module_enabled", return_value=True)):
        assert notices.eligible(envelope) is False


def test_an_invitation_notice_needs_the_invitation_still_open():
    from apps.events.models import EventCollaborator
    rows = mock.Mock()
    with (mock.patch("apps.makerspaces.servability.is_servable", return_value=True),
          mock.patch("apps.makerspaces.platform.module_enabled", return_value=True),
          mock.patch.object(EventCollaborator, "objects", rows)):
        rows.filter.return_value.exists.return_value = False
        assert notices.eligible(_envelope(notices.INVITED)) is False
        rows.filter.return_value.exists.return_value = True
        assert notices.eligible(_envelope(notices.INVITED)) is True
        assert rows.filter.call_args.kwargs == {"pk": 5, "makerspace_id": 2, "event_id": 9, "status": "invited"}
        assert notices.eligible(_envelope(notices.ACCEPTED)) is True


def test_events_off_in_the_receiving_space_stops_the_notice():
    with (mock.patch("apps.makerspaces.servability.is_servable", return_value=True),
          mock.patch("apps.makerspaces.platform.module_enabled", return_value=False)):
        assert notices.eligible(_envelope()) is False


# --- PostgreSQL ---------------------------------------------------------------------------------------------------

def _world(tag):
    from tests.events.collab_helpers import make_event
    from tests.events.test_event_series_collaboration import client_for, make_manager, make_space
    host, partner = make_space(f"fxd-host-{tag}"), make_space(f"fxd-partner-{tag}")
    host_manager, partner_manager = make_manager(host, f"fxd-hm-{tag}"), make_manager(partner, f"fxd-pm-{tag}")
    return host, partner, host_manager, partner_manager, client_for(host_manager), client_for(partner_manager), \
        make_event(host)


def _envelopes(space, event_name):
    from apps.integrations.models_contract import NotificationEnvelope
    return NotificationEnvelope.objects.filter(makerspace=space, source_kind=notices.SOURCE, event=event_name)


@pytest.mark.django_db
def test_an_invite_creates_an_envelope_for_the_partner_tenant():
    from django.urls import reverse
    host, partner, _hm, partner_manager, host_client, _pc, event = _world("invite")
    response = host_client.put(reverse("admin-event-collaborators", args=[event.pk]), {"slugs": [partner.slug]},
                               format="json")
    assert response.status_code == 200, response.data
    rows = _envelopes(partner, notices.INVITED)
    assert set(rows.values_list("recipient_id", flat=True)) == {partner_manager.pk}
    assert not _envelopes(host, notices.INVITED).exists()


@pytest.mark.django_db
def test_the_partner_can_leave_an_accepted_collaboration_and_the_host_hears():
    from django.urls import reverse
    from apps.audit.models import AuditLog
    from apps.events.models import EventCollaborator
    host, partner, host_manager, _pm, host_client, partner_client, event = _world("leave")
    host_client.put(reverse("admin-event-collaborators", args=[event.pk]), {"slugs": [partner.slug]}, format="json")
    row = EventCollaborator.objects.get(event=event, makerspace=partner)
    respond = reverse("admin-event-collaboration-respond", args=[row.pk])
    assert partner_client.post(respond, {"accept": True}, format="json").status_code == 200
    assert set(_envelopes(host, notices.ACCEPTED).values_list("recipient_id", flat=True)) == {host_manager.pk}
    left = partner_client.post(respond, {"accept": False}, format="json")
    assert left.status_code == 200, left.data
    row.refresh_from_db()
    assert row.status == EventCollaborator.Status.DECLINED
    assert AuditLog.objects.filter(action="event.collaboration_left", makerspace=partner).exists()
    assert set(_envelopes(host, notices.LEFT).values_list("recipient_id", flat=True)) == {host_manager.pk}
    assert not _envelopes(host, notices.DECLINED).exists()


@pytest.mark.django_db
def test_removing_a_partner_tells_the_partner():
    from django.urls import reverse
    from apps.events.models import EventCollaborator
    host, partner, _hm, partner_manager, host_client, _pc, event = _world("remove")
    host_client.put(reverse("admin-event-collaborators", args=[event.pk]), {"slugs": [partner.slug]}, format="json")
    row = EventCollaborator.objects.get(event=event, makerspace=partner)
    removed = host_client.post(reverse("admin-event-collaboration-remove", args=[row.pk]), {}, format="json")
    assert removed.status_code == 204
    assert set(_envelopes(partner, notices.REMOVED).values_list("recipient_id", flat=True)) == {partner_manager.pk}
