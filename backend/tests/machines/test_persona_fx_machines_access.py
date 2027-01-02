"""persona-fx-machines F4: revoking machine access records why and stops what it no longer admits."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.machines.access_grants_services import grant_access
from apps.machines.models import Machine, MachineAccessGrant, MachineSession
from tests.machines.session_helpers import open_session, session_world

pytestmark = pytest.mark.django_db


def granted(slug):
    w = session_world(slug, billing=False)
    Machine.objects.filter(pk__in=[m.pk for m in w.machines]).update(open_to_all_members=False)
    machine = Machine.objects.get(pk=w.machines[0].pk)
    row = grant_access(w.staff, w.space, w.member, machine=machine)
    client = APIClient()
    client.force_authenticate(w.staff)
    return w, machine, row, client


def revoke(client, row, body):
    return client.post(reverse("admin-machine-access-revoke", args=[row.pk]), body, format="json")


def test_revoke_with_a_live_session_stops_it_and_audits_the_reason():
    w, machine, row, client = granted("fx-revoke-live")
    session = open_session(w, machine=machine, minutes_ago=5)
    response = revoke(client, row, {"reason": "Unsafe use of the laser"})
    assert response.status_code == 200, response.content
    session.refresh_from_db()
    assert session.ended_at is not None and session.flagged
    assert session.stop_reason == MachineSession.StopReason.STAFF
    stopped = [log.meta for log in AuditLog.objects.filter(action="machine_session.auto_stopped")
               if log.meta.get("session_id") == session.pk]
    assert [meta["cause"] for meta in stopped] == ["access_revoked"]
    revoked = AuditLog.objects.get(action="machine_access.revoked", meta__member_id=w.member.pk)
    assert revoked.meta["reason"] == "Unsafe use of the laser"


def test_blank_or_missing_reason_is_a_400_and_revokes_nothing():
    _w, _machine, row, client = granted("fx-revoke-blank")
    assert revoke(client, row, {"reason": "  "}).status_code == 400
    assert revoke(client, row, {}).status_code == 400
    assert MachineAccessGrant.objects.get(pk=row.pk).revoked_at is None


def test_a_type_wide_grant_keeps_the_session_running():
    w, machine, row, client = granted("fx-revoke-still")
    grant_access(w.staff, w.space, w.member, machine_type=machine.machine_type)
    session = open_session(w, machine=machine, minutes_ago=5)
    assert revoke(client, row, {"reason": "Moved to a type-wide grant"}).status_code == 200
    session.refresh_from_db()
    assert session.ended_at is None


def test_a_checked_out_member_sends_a_job_but_a_guest_and_a_session_still_need_check_in(monkeypatch):
    """persona-fx-machines F5 (decision 2132): job intake is planning for a member; machine start is not."""
    from apps.machines import sessions_service
    from apps.machines.sessions_rules import SessionRefused
    from apps.presence.guard import PresenceRequired
    from apps.presence.guest_guard import require_member_or_guest
    from apps.machines.public_intake_access import require_public_machine_requester
    from tests.machines.eta_helpers import enable
    from tests.machines.session_helpers import features
    w = session_world("fx-job-home", billing=False, checked_in=False)
    enable(w.space, "membership", "presence")
    features(w.space, {"machines.job_requests"})
    active = require_public_machine_requester(w.member, w.space)  # no PresenceRequired for a member
    assert active.membership is not None and active.session is None
    with pytest.raises((PresenceRequired, SessionRefused, Exception)):
        sessions_service.start(w.machines[0], w.member, actor=w.member, source="member_qr")
    assert not MachineSession.objects.filter(member=w.member).exists()
    calls = []
    monkeypatch.setattr("apps.presence.guest_guard.require_member_or_guest",
                        lambda *a, **k: calls.append(k) or require_member_or_guest(*a, **k))
    from tests.return_helpers import make_user
    guest = make_user("fx-job-guest", access_status="active")
    with pytest.raises(Exception):
        require_public_machine_requester(guest, w.space)
    assert calls == [{}]  # the non-member takes the presence path, never `planning`


def _listed(client, w, **params):
    response = client.get(reverse("admin-machine-access", args=[w.space.pk]), params)
    assert response.status_code == 200, response.content
    return {row["id"]: row for row in response.json()["results"]}


def test_a_type_wide_grant_shows_on_every_machine_and_a_type_list_shows_machine_grants():
    """persona-fx-machines F15."""
    w, machine, row, client = granted("fx-access-list")
    typewide = grant_access(w.staff, w.space, w.member, machine_type=machine.machine_type)
    for each in w.machines:
        listed = _listed(client, w, machine_id=each.pk)
        assert typewide.pk in listed and listed[typewide.pk]["can_revoke"] is True
    assert row.pk not in _listed(client, w, machine_id=w.machines[1].pk)
    assert {row.pk, typewide.pk} <= set(_listed(client, w, machine_type_id=machine.machine_type_id))


def test_without_type_scope_the_type_grant_is_read_only_on_the_machine(monkeypatch):
    from apps.admin_api import views_machine_access
    w, machine, _row, client = granted("fx-access-noscope")
    typewide = grant_access(w.staff, w.space, w.member, machine_type=machine.machine_type)
    monkeypatch.setattr(views_machine_access, "can_grant",
                        lambda user, space, machine=None, machine_type=None: machine is not None)
    listed = _listed(client, w, machine_id=machine.pk)
    assert listed[typewide.pk]["can_revoke"] is False
    assert typewide.pk not in _listed(client, w)  # unfiltered: no machine admits it
    assert revoke(client, typewide, {"reason": "Not mine to revoke"}).status_code == 404
    assert MachineAccessGrant.objects.get(pk=typewide.pk).revoked_at is None
