from tests.account_split.sweep_g2_helpers import staff_user
from datetime import time, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.events import services_series, services_series_collaboration
from apps.events.models import (
    EventCollaborator,
    EventRegistration,
    EventSeries,
    EventSeriesCollaborator,
)
from apps.makerspaces.models import (
    DEFAULT_ENABLED_MODULES,
    Makerspace,
    MakerspaceMembership,
)

pytestmark = pytest.mark.django_db


def make_space(slug):
    return Makerspace.objects.create(
        name=slug,
        slug=slug,
        enabled_modules=sorted({*DEFAULT_ENABLED_MODULES, "events"}),
    )


def make_manager(space, username):
    return staff_user(space, username)


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def make_series(space, actor):
    return services_series.create_series(
        makerspace=space,
        actor=actor,
        title="Partner workshop",
        recurrence_timezone="UTC",
        dtstart_local_date=(timezone.now() + timedelta(days=1)).date(),
        dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY",
        duration_minutes=60,
    )


def test_acceptance_projects_once_to_current_and_future_occurrences(monkeypatch):
    host, visitor = make_space("series-host"), make_space("series-visitor")
    host_manager = make_manager(host, "series-host-manager")
    visitor_manager = make_manager(visitor, "series-visitor-manager")
    series, initial = make_series(host, host_manager)
    rows = services_series_collaboration.invite_collaborators(
        series, actor=host_manager, slugs=[visitor.slug, visitor.slug]
    )
    invitation = rows.get()

    inbox = client_for(visitor_manager).get(
        reverse(
            "admin-event-series-collaboration-inbox",
            kwargs={"makerspace_id": visitor.pk},
        )
    )
    services_series_collaboration.respond(
        invitation, actor=visitor_manager, accept=True
    )

    assert inbox.status_code == 200
    assert [row["id"] for row in inbox.data] == [invitation.pk]
    assert EventCollaborator.objects.filter(
        source_series_collaboration=invitation,
        status=EventCollaborator.Status.ACCEPTED,
    ).count() == len(initial)

    advanced = timezone.now() + timedelta(days=30)
    monkeypatch.setattr(services_series.timezone, "now", lambda: advanced)
    _series, added = services_series.extend_series(series, actor=host_manager)
    assert added
    assert EventCollaborator.objects.filter(
        source_series_collaboration=invitation
    ).count() == len(initial) + len(added)


def test_removal_drops_projections_without_erasing_registration_history():
    host, visitor = make_space("series-remove-host"), make_space("series-remove-visitor")
    host_manager = make_manager(host, "series-remove-host-manager")
    visitor_manager = make_manager(visitor, "series-remove-visitor-manager")
    series, occurrences = make_series(host, host_manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=host_manager, slugs=[visitor.slug]
    ).get()
    services_series_collaboration.respond(
        invitation, actor=visitor_manager, accept=True
    )
    registration = EventRegistration.objects.create(
        event=occurrences[0],
        name="Visitor",
        email="series-visitor@example.test",
        phone="123",
        registered_via_makerspace=visitor,
    )

    services_series_collaboration.remove_collaborator(
        invitation.pk, actor=host_manager
    )

    assert not EventCollaborator.objects.filter(
        source_series_collaboration_id=invitation.pk
    ).exists()
    assert EventRegistration.objects.filter(pk=registration.pk).exists()


def test_scheduled_extension_retries_with_the_lower_pk_partner(monkeypatch):
    from apps.events.tasks import extend_published_series

    visitor, host = make_space("series-sweep-visitor"), make_space("series-sweep-host")
    host_manager = make_manager(host, "series-sweep-host-manager")
    visitor_manager = make_manager(visitor, "series-sweep-visitor-manager")
    series, initial = make_series(host, host_manager)
    services_series.publish_series(series, actor=host_manager)
    invitation = services_series_collaboration.invite_collaborators(series, actor=host_manager, slugs=[visitor.slug]).get()
    services_series_collaboration.respond(invitation, actor=visitor_manager, accept=True)

    discover = services_series_collaboration.accepted_series_tenant_ids
    lock = services_series_collaboration.makerspace_write_boundary
    scopes = []

    def stale_first_read(series_id):
        return discover(series_id) if scopes else set()

    def capture_scope(ids, **kwargs):
        scopes.append((tuple(sorted(ids)), kwargs["no_key"]))
        return lock(ids, **kwargs)

    monkeypatch.setattr(services_series_collaboration, "accepted_series_tenant_ids", stale_first_read)
    monkeypatch.setattr(services_series_collaboration, "makerspace_write_boundary", capture_scope)
    advanced = timezone.now() + timedelta(days=30)
    monkeypatch.setattr(timezone, "now", lambda: advanced)

    extend_published_series()

    assert scopes == [((host.pk,), False), ((visitor.pk, host.pk), False)]
    new_occurrences = series.occurrences.exclude(pk__in=[event.pk for event in initial])
    assert new_occurrences.exists()
    assert EventCollaborator.objects.filter(
        event__in=new_occurrences, source_series_collaboration=invitation, makerspace=visitor,
        status=EventCollaborator.Status.ACCEPTED,
    ).count() == new_occurrences.count()


@pytest.mark.parametrize("action", ["publish", "update"])
def test_series_write_declares_partners_even_without_occurrence_projections(monkeypatch, action):
    from apps.core.makerspace_admission import write_ids
    from apps.events import services_write_boundary

    visitor, host = make_space("series-empty-visitor"), make_space("series-empty-host")
    host_manager = make_manager(host, "series-empty-host-manager")
    visitor_manager = make_manager(visitor, "series-empty-visitor-manager")
    series, initial = make_series(host, host_manager)
    invitation = services_series_collaboration.invite_collaborators(series, actor=host_manager, slugs=[visitor.slug]).get()
    advanced = max(event.ends_at for event in initial) + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: advanced)
    services_series_collaboration.respond(invitation, actor=visitor_manager, accept=True)
    assert not EventCollaborator.objects.filter(source_series_collaboration=invitation).exists()

    lock = services_write_boundary.makerspace_write_boundary
    series_scopes = []

    def capture_scope(ids, **kwargs):
        series_scopes.append((tuple(sorted(ids)), kwargs["pii_tenants"], set(write_ids(ids, kwargs["role"]))))
        return lock(ids, **kwargs)

    monkeypatch.setattr(services_write_boundary, "makerspace_write_boundary", capture_scope)
    if action == "publish":
        services_series.publish_series(series, actor=host_manager)
    else:
        services_series.update_series(series, actor=host_manager, title="Updated partner workshop")

    assert series_scopes[0] == ((visitor.pk, host.pk), {host.pk}, {visitor.pk, host.pk})
    assert EventCollaborator.objects.filter(source_series_collaboration=invitation, makerspace=visitor).exists()


@pytest.mark.parametrize("freeze", ["host_migrated", "partner_quiesced", "before_failure_recording"])
def test_scheduled_extension_respects_closed_source_gates(monkeypatch, freeze):
    from apps.audit.models import AuditLog
    from apps.events import tasks
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    host, partner = make_space("series-frozen-host"), make_space("series-frozen-partner")
    manager = make_manager(host, "series-frozen-host-manager")
    series, initial = make_series(host, manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=manager, slugs=[partner.slug],
    ).get()
    services_series_collaboration.respond(invitation, actor=make_manager(partner, "series-frozen-partner-manager"),
                                            accept=True)
    EventSeries.objects.filter(pk=series.pk).update(status=EventSeries.Status.PUBLISHED)
    projection_ids = set(EventCollaborator.objects.filter(
        source_series_collaboration=invitation,
    ).values_list("pk", flat=True))
    advanced = timezone.now() + timedelta(days=30)
    monkeypatch.setattr(timezone, "now", lambda: advanced)

    def close_gate(space, state):
        SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
            "state": state, "owner_id": SourceMigrationGate.new_owner_id(),
            "heartbeat_at": advanced, "lease_expires_at": advanced + timedelta(hours=1),
        })

    if freeze == "before_failure_recording":
        def fail_materialization(*args, **kwargs):
            raise ValueError("bad recurrence")

        monkeypatch.setattr(tasks, "_materialize_locked", fail_materialization)
        monkeypatch.setattr(tasks.logger, "exception",
                            lambda *args, **kwargs: close_gate(host, SourceMigrationGate.State.MIGRATED_OUT))
    elif freeze == "partner_quiesced":
        close_gate(partner, SourceMigrationGate.State.QUIESCED)
    else:
        close_gate(host, SourceMigrationGate.State.MIGRATED_OUT)

    tasks.extend_published_series()

    series.refresh_from_db()
    assert set(series.occurrences.values_list("pk", flat=True)) == {event.pk for event in initial}
    assert set(EventCollaborator.objects.filter(source_series_collaboration=invitation)
               .values_list("pk", flat=True)) == projection_ids
    assert series.last_generation_error_code == ""
    assert not AuditLog.objects.filter(makerspace=host, action="event.series_generation_failed").exists()


@pytest.mark.parametrize("tenant", ["host", "partner"])
def test_scheduled_extension_rechecks_read_only_under_makerspace_locks(monkeypatch, tenant):
    from apps.core import lock_order
    from apps.events import tasks
    from apps.space_controls.models import SpaceControlState

    host, partner = make_space("series-read-only-host"), make_space("series-read-only-partner")
    manager = make_manager(host, "series-read-only-host-manager")
    series, initial = make_series(host, manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=manager, slugs=[partner.slug],
    ).get()
    services_series_collaboration.respond(invitation, actor=make_manager(partner, "series-read-only-partner-manager"),
                                            accept=True)
    services_series.publish_series(series, actor=manager)
    projection_ids = set(EventCollaborator.objects.filter(source_series_collaboration=invitation)
                         .values_list("pk", flat=True))
    advanced = timezone.now() + timedelta(days=30)
    monkeypatch.setattr(timezone, "now", lambda: advanced)
    lock = lock_order.lock_makerspace_rows
    attempts = []

    def switch_before_lock(ids, **kwargs):
        attempts.append(set(ids))
        # The control changes after admission and is visible at lock acquisition.
        SpaceControlState.objects.update_or_create(makerspace=host if tenant == "host" else partner, defaults={
            "read_only_at": advanced, "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
        })
        return lock(ids, **kwargs)

    monkeypatch.setattr(lock_order, "lock_makerspace_rows", switch_before_lock)
    tasks.extend_published_series()

    assert attempts == [{host.pk, partner.pk}]
    assert set(series.occurrences.values_list("pk", flat=True)) == {event.pk for event in initial}
    assert set(EventCollaborator.objects.filter(source_series_collaboration=invitation)
               .values_list("pk", flat=True)) == projection_ids
    series.refresh_from_db()
    assert series.last_generation_error_code == ""


@pytest.mark.parametrize("stage", ["materialization", "failure_recording"])
def test_scope_retry_exhaustion_defers_only_one_series(monkeypatch, caplog, stage):
    from apps.audit.models import AuditLog
    from apps.events import tasks
    from apps.events.services_write_boundary import SCOPE_RETRIES

    host, partner = make_space("series-deferred-host"), make_space("series-deferred-partner")
    manager = make_manager(host, "series-deferred-host-manager")
    first, first_initial = make_series(host, manager)
    later, later_initial = make_series(host, manager)
    for series in (first, later):
        services_series.publish_series(series, actor=manager)
    advanced = timezone.now() + timedelta(days=30)
    monkeypatch.setattr(timezone, "now", lambda: advanced)
    discover = services_series_collaboration.accepted_series_tenant_ids
    materialize = tasks._materialize_locked
    changing = stage == "materialization"
    attempts = 0

    def discovery(series_id):
        nonlocal attempts
        if series_id == first.pk and changing:
            attempts += 1
            return set() if attempts % 2 else {partner.pk}
        return discover(series_id)

    def materialize_or_fail(series, **kwargs):
        nonlocal changing
        if series.pk == first.pk and stage == "failure_recording":
            changing = True
            raise ValueError("broken recurrence")
        return materialize(series, **kwargs)

    monkeypatch.setattr(services_series_collaboration, "accepted_series_tenant_ids", discovery)
    monkeypatch.setattr(tasks, "_materialize_locked", materialize_or_fail)
    tasks.extend_published_series()

    assert attempts == 2 * SCOPE_RETRIES
    records = [record for record in caplog.records if record.message == "event_series_extension_deferred"]
    assert [(record.series_id, record.error_code) for record in records] == [(first.pk, "scope_changed")]
    first.refresh_from_db()
    assert first.last_generation_error_code == ""
    assert not AuditLog.objects.filter(makerspace=host, action="event.series_generation_failed").exists()
    assert set(first.occurrences.values_list("pk", flat=True)) == {event.pk for event in first_initial}
    assert later.occurrences.exclude(pk__in=[event.pk for event in later_initial]).exists()

    changing = False
    monkeypatch.setattr(tasks, "_materialize_locked", materialize)
    tasks.extend_published_series()
    assert first.occurrences.exclude(pk__in=[event.pk for event in first_initial]).exists()


def test_projected_occurrence_collaborators_must_be_managed_on_series():
    host, visitor = make_space("series-projected-host"), make_space("series-projected-visitor")
    host_manager = make_manager(host, "series-projected-host-manager")
    visitor_manager = make_manager(visitor, "series-projected-visitor-manager")
    series, occurrences = make_series(host, host_manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=host_manager, slugs=[visitor.slug]
    ).get()
    services_series_collaboration.respond(
        invitation, actor=visitor_manager, accept=True
    )

    response = client_for(host_manager).put(
        reverse("admin-event-collaborators", kwargs={"pk": occurrences[0].pk}),
        {"slugs": []},
        format="json",
    )

    assert response.status_code == 409
    assert response.data["code"] == "use_series_collaborators"


def test_series_detail_does_not_leak_across_tenants():
    host, outsider = make_space("series-private-host"), make_space("series-outsider")
    host_manager = make_manager(host, "series-private-host-manager")
    outsider_manager = make_manager(outsider, "series-outsider-manager")
    series, _occurrences = make_series(host, host_manager)

    response = client_for(outsider_manager).get(
        reverse("admin-event-series-detail", kwargs={"pk": series.pk})
    )

    assert response.status_code == 404
    assert EventSeriesCollaborator.objects.count() == 0


def test_screens_01a_f1_an_unread_partner_list_cannot_remove_an_accepted_series_partner():
    host, visitor, third = make_space("f1-host"), make_space("f1-visitor"), make_space("f1-third")
    manager, visitor_manager = make_manager(host, "f1-manager"), make_manager(visitor, "f1-visitor-manager")
    series, _ = make_series(host, manager)
    invitation = services_series_collaboration.invite_collaborators(
        series, actor=manager, slugs=[visitor.slug]).get()
    services_series_collaboration.respond(invitation, actor=visitor_manager, accept=True)
    url = reverse("admin-event-series-collaborators", kwargs={"pk": series.pk})
    client = client_for(manager)

    refused = client.put(url, {"slugs": [third.slug], "expected_slugs": []}, format="json")
    assert refused.status_code == 409
    assert refused.data["code"] == "stale_collaborators"
    assert EventSeriesCollaborator.objects.get(series=series).makerspace_id == visitor.pk
    assert EventCollaborator.objects.filter(event__series=series, makerspace=visitor).exists()

    allowed = client.put(url, {"slugs": [visitor.slug, third.slug], "expected_slugs": [visitor.slug]}, format="json")
    assert allowed.status_code == 200
    assert EventSeriesCollaborator.objects.filter(series=series).count() == 2
