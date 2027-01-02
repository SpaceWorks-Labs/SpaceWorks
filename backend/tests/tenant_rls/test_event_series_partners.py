from datetime import timedelta

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.encryption.models import PiiMakerspaceWriteFence
from apps.core.makerspace_admission import write_ids
from apps.events import services_series_collaboration as collaboration
from apps.events.models import Event, EventCollaborator, EventSeries
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_rls.context import tenant_context
from apps.tenant_rls.role_contract import statement_mode
from tests.events.test_event_series_collaboration import client_for, make_manager, make_series, make_space


@pytest.fixture
def series_partner_invite(probe):
    assert not probe.failed
    assert statement_mode(connection) == "enforce"
    partner, host = make_space("rls-series-partner"), make_space("rls-series-host")
    manager = make_manager(host, "rls-series-host-manager")
    partner_manager = make_manager(partner, "rls-series-partner-manager")
    series, initial = make_series(host, manager)
    invite = collaboration.invite_collaborators(series, actor=manager, slugs=[partner.slug]).get()
    return series, initial, invite, manager, partner_manager, partner


def _read_only(space):
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
    })


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("blocked", ["host", "partner"])
def test_standalone_title_edit_only_requires_host_write_admission(probe, blocked):
    assert not probe.failed
    assert statement_mode(connection) == "enforce"
    host, partner = make_space("rls-draft-host"), make_space("rls-draft-partner")
    manager = make_manager(host, "rls-draft-manager")
    start = timezone.now() + timedelta(days=1)
    event = Event.objects.create(makerspace=host, created_by=manager, title="Draft workshop",
                                 starts_at=start, ends_at=start + timedelta(hours=1), status=Event.Status.DRAFT)
    collaborator = EventCollaborator.objects.create(event=event, makerspace=partner, status="accepted")
    assert event.series_id is None and not event.registrations.exists()
    _read_only(host if blocked == "host" else partner)

    with tenant_context(host.pk, label="tests.event_host"):
        assert event.collaborators.filter(pk=collaborator.pk, status="accepted").exists()
        response = client_for(manager).patch(reverse("admin-event-detail", args=[event.pk]),
                                              {"title": "Edited draft workshop"}, format="json")

    expected = (423, "space_read_only") if blocked == "host" else (200, None)
    assert (response.status_code, response.json().get("code")) == expected, response.content
    event.refresh_from_db()
    assert event.title == ("Draft workshop" if blocked == "host" else "Edited draft workshop")
    assert event.collaborators.filter(pk=collaborator.pk, status="accepted").exists()


@pytest.fixture
def series_without_projections(series_partner_invite, monkeypatch):
    series, initial, invite, manager, partner_manager, partner = series_partner_invite
    advanced = max(event.ends_at for event in initial) + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: advanced)
    collaboration.respond(invite, actor=partner_manager, accept=True)
    assert not EventCollaborator.objects.filter(source_series_collaboration=invite).exists()
    return series, invite, manager, partner


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("action", ["publish", "update"])
@pytest.mark.parametrize("read_only", [False, True])
def test_series_projects_partner_under_host_rls(series_without_projections, action, read_only):
    series, invite, manager, partner = series_without_projections
    assert PiiMakerspaceWriteFence.objects.get(makerspace=partner).state == "open"
    if read_only:
        _read_only(partner)
    occurrence_ids = set(series.occurrences.values_list("pk", flat=True))
    client = client_for(manager)
    with tenant_context(series.makerspace_id, label="tests.series_host"):
        assert collaboration.accepted_series_tenant_ids(series.pk) == {partner.pk}
        assert not PiiMakerspaceWriteFence.objects.filter(makerspace=partner).exists()
        if action == "publish":
            response = client.post(reverse("admin-event-series-publish", args=[series.pk]), {}, format="json")
        else:
            response = client.patch(reverse("admin-event-series-detail", args=[series.pk]),
                                    {"title": "Updated partner workshop"}, format="json")

    if read_only:
        assert (response.status_code, response.json()["code"]) == (423, "space_read_only")
        assert set(series.occurrences.values_list("pk", flat=True)) == occurrence_ids
        assert not EventCollaborator.objects.filter(source_series_collaboration=invite).exists()
        return
    assert (response.status_code, response.json().get("code")) == (200, None), response.content
    assert response.data["series"]["id"] == series.pk
    if action == "publish":
        assert response.data["series"]["status"] == EventSeries.Status.PUBLISHED
    else:
        assert response.data["series"]["title"] == "Updated partner workshop"
    assert EventCollaborator.objects.filter(source_series_collaboration=invite, makerspace=partner,
                                            status=EventCollaborator.Status.ACCEPTED).exists()


@pytest.mark.django_db(transaction=True)
def test_series_edit_keeps_existing_partner_projections_lock_only_under_host_rls(series_partner_invite, monkeypatch):
    from apps.events import services_write_boundary

    series, initial, invite, manager, partner_manager, partner = series_partner_invite
    collaboration.respond(invite, actor=partner_manager, accept=True)
    projections = EventCollaborator.objects.filter(
        source_series_collaboration=invite, makerspace=partner, status=EventCollaborator.Status.ACCEPTED,
    )
    assert set(projections.values_list("event_id", flat=True)) == {event.pk for event in initial}
    assert PiiMakerspaceWriteFence.objects.get(makerspace=partner).state == "open"
    _read_only(partner)
    lock = services_write_boundary.makerspace_write_boundary
    scopes = []

    def capture_scope(ids, **kwargs):
        scopes.append((set(ids), set(kwargs["pii_tenants"]), set(write_ids(ids, kwargs["role"]))))
        return lock(ids, **kwargs)

    monkeypatch.setattr(services_write_boundary, "makerspace_write_boundary", capture_scope)
    with tenant_context(series.makerspace_id, label="tests.series_host"):
        assert not PiiMakerspaceWriteFence.objects.filter(makerspace=partner).exists()
        response = client_for(manager).patch(reverse("admin-event-series-detail", args=[series.pk]),
                                              {"title": "Edited projected series"}, format="json")

    assert (response.status_code, response.json().get("code")) == (200, None), response.content
    assert response.data["series"]["title"] == "Edited projected series"
    host = {series.makerspace_id}
    assert scopes and all(scope == (host | {partner.pk}, host, host) for scope in scopes)
    assert set(projections.values_list("event_id", flat=True)) == {event.pk for event in initial}


@pytest.mark.django_db(transaction=True)
def test_manual_extension_refuses_partner_gate_hidden_by_host_rls(series_without_projections):
    series, invite, manager, partner = series_without_projections
    SourceMigrationGate.objects.update_or_create(makerspace=partner, defaults={
        "state": SourceMigrationGate.State.QUIESCED, "owner_id": SourceMigrationGate.new_owner_id(),
        "heartbeat_at": timezone.now(), "lease_expires_at": timezone.now() + timedelta(hours=1),
    })
    occurrence_ids = set(series.occurrences.values_list("pk", flat=True))
    with tenant_context(series.makerspace_id, label="tests.series_host"):
        assert not SourceMigrationGate.objects.filter(makerspace=partner).exists()
        response = client_for(manager).post(reverse("admin-event-series-extend", args=[series.pk]), {}, format="json")

    assert (response.status_code, response.json()["code"]) == (423, "tenant_migration_quiesced")
    assert set(series.occurrences.values_list("pk", flat=True)) == occurrence_ids
    assert not EventCollaborator.objects.filter(source_series_collaboration=invite).exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("action", ["remove", "replace"])
def test_series_collaboration_cannot_delete_read_only_partner_projections(series_partner_invite, action):
    series, initial, invite, manager, partner_manager, partner = series_partner_invite
    collaboration.respond(invite, actor=partner_manager, accept=True)
    projections = EventCollaborator.objects.filter(source_series_collaboration=invite, makerspace=partner)
    occurrence_ids = {event.pk for event in initial}
    assert set(projections.values_list("event_id", flat=True)) == occurrence_ids
    _read_only(partner)

    client = client_for(manager)
    with tenant_context(series.makerspace_id, label="tests.series_host"):
        assert not SpaceControlState.objects.filter(makerspace=partner).exists()
        if action == "remove":
            response = client.post(reverse("admin-event-series-collaboration-remove", args=[invite.pk]))
        else:
            response = client.put(reverse("admin-event-series-collaborators", args=[series.pk]),
                                  {"slugs": []}, format="json")

    assert (response.status_code, response.json()["code"]) == (423, "space_read_only")
    invite.refresh_from_db()
    assert invite.status == invite.Status.ACCEPTED
    assert set(projections.values_list("event_id", flat=True)) == occurrence_ids


@pytest.mark.django_db(transaction=True)
def test_replace_leaves_unchanged_read_only_partner_admitted_as_lock_only(series_partner_invite):
    series, _, invite, manager, partner_manager, partner = series_partner_invite
    collaboration.respond(invite, actor=partner_manager, accept=True)
    _read_only(partner)
    added = make_space("rls-series-new-partner")

    with tenant_context(series.makerspace_id, label="tests.series_host"):
        response = client_for(manager).put(reverse("admin-event-series-collaborators", args=[series.pk]),
                                           {"slugs": [partner.slug, added.slug]}, format="json")

    assert response.status_code == 200, response.content
    assert dict(series.collaborators.values_list("makerspace_id", "status")) == {
        partner.pk: invite.Status.ACCEPTED, added.pk: invite.Status.INVITED,
    }


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("duration", [10**20, 2_147_483_647])
def test_series_update_validates_duration_before_partner_scope_expansion(series_partner_invite, monkeypatch, duration):
    from apps.events import services_series_update

    series, initial, invite, manager, partner_manager, partner = series_partner_invite
    collaboration.respond(invite, actor=partner_manager, accept=True)

    def unexpected_expansion(*args, **kwargs):
        raise AssertionError("Invalid duration reached recurrence expansion")

    monkeypatch.setattr(services_series_update, "materialization_writes", unexpected_expansion)
    with tenant_context(series.makerspace_id, label="tests.series_host"):
        response = client_for(manager).patch(reverse("admin-event-series-detail", args=[series.pk]),
                                             {"duration_minutes": duration}, format="json")

    assert response.status_code == 400
    assert set(response.json()) == {"duration_minutes"}
    assert response.data["duration_minutes"][0].code == "invalid"
    series.refresh_from_db()
    assert series.duration_minutes == 60
    assert set(series.occurrences.values_list("pk", flat=True)) == {event.pk for event in initial}
    assert EventCollaborator.objects.filter(source_series_collaboration=invite, makerspace=partner).count() == len(initial)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("blocked", [None, "read_only", "quiesced"])
def test_remove_manually_archived_partner_keeps_locked_write_policy(series_partner_invite, blocked):
    series, initial, invite, manager, partner_manager, partner = series_partner_invite
    collaboration.respond(invite, actor=partner_manager, accept=True)
    projections = EventCollaborator.objects.filter(source_series_collaboration=invite)
    retained = set(projections.values_list("pk", flat=True))
    assert len(retained) == len(initial)
    partner.archived_at = timezone.now()
    partner.save(update_fields=["archived_at"])
    if blocked == "read_only":
        _read_only(partner)
    elif blocked == "quiesced":
        SourceMigrationGate.objects.update_or_create(makerspace=partner, defaults={
            "state": SourceMigrationGate.State.QUIESCED, "owner_id": SourceMigrationGate.new_owner_id(),
            "heartbeat_at": timezone.now(), "lease_expires_at": timezone.now() + timedelta(hours=1),
        })

    with tenant_context(series.makerspace_id, label="tests.series_host"):
        response = client_for(manager).post(reverse("admin-event-series-collaboration-remove", args=[invite.pk]))

    if blocked is None:
        assert (response.status_code, response.content) == (204, b"")
        assert not type(invite).objects.filter(pk=invite.pk).exists()
        assert not projections.exists()
    else:
        expected = "space_read_only" if blocked == "read_only" else "tenant_migration_quiesced"
        assert (response.status_code, response.json()["code"]) == (423, expected)
        assert type(invite).objects.filter(pk=invite.pk).exists()
        assert set(projections.values_list("pk", flat=True)) == retained
