from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.lock_order import enter_pii_fence
from apps.accounts import rbac
from apps.accounts.models import User
from apps.events import notification_envelopes, notifications
from apps.events.models import Event, EventOrganizer, EventRegistration
from apps.events.serializers_collaborators import CollaborativeEventSerializer
from apps.events.serializers_public import PublicEventSerializer
from apps.integrations import fanout_jobs
from apps.integrations.models_contract import NotificationEnvelope
from apps.makerspaces import lifecycle
from apps.makerspaces.models import Makerspace
from apps.operations.reports_events import build_event_attendance
from apps.organizations.models import (
    Organization,
    OrganizationMakerspace,
    OrganizationMembership,
)
from tests.events.collab_helpers import make_staff
from tests.lock_order_tracker import track_lock_order


pytestmark = pytest.mark.django_db


def make_space(slug):
    return Makerspace.objects.create(name=slug.title(), slug=slug)


def make_user(slug, **values):
    values.setdefault("access_status", User.AccessStatus.ACTIVE)
    factory = (User.objects.create_superuser if values.pop("is_superuser", False)
               else User.objects.create_user)
    return factory(username=slug, email=f"{slug}@example.test", **values)


def make_event(space, title="Organized event"):
    start = timezone.now() + timedelta(hours=1)
    return Event.objects.create(
        makerspace=space,
        title=title,
        starts_at=start,
        ends_at=start + timedelta(hours=2),
        status=Event.Status.PUBLISHED,
        is_public=True,
    )


def make_org(slug):
    return Organization.objects.create(name=slug.title(), slug=slug)


def link(organization, makerspace):
    return OrganizationMakerspace.objects.create(
        organization=organization,
        makerspace=makerspace,
        relationship=OrganizationMakerspace.Relationship.AFFILIATE,
    )


def grant(organization, user, actions):
    return OrganizationMembership.objects.create(
        organization=organization,
        user=user,
        granted_actions=actions,
    )


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def detail_url(event):
    return reverse("admin-event-detail", kwargs={"pk": event.pk})


def test_unlinked_organizer_can_manage_only_its_exact_event():
    venue, linked_space = make_space("org-event-venue"), make_space("org-home")
    event = make_event(venue)
    other = make_event(venue, "Not organized")
    organization, actor = make_org("event-builders"), make_user("org-editor")
    link(organization, linked_space)
    grant(organization, actor, [rbac.Action.MANAGE_EVENTS])
    EventOrganizer.objects.create(event=event, organization=organization)
    registration = EventRegistration.objects.create(
        event=event, name="Organizer guest", email="organizer@example.test", phone="1"
    )
    event.registration_requires_approval = True
    event.save(update_fields=["registration_requires_approval"])
    pending = EventRegistration.objects.create(
        event=event, name="Pending guest", email="pending-organizer@example.test",
        phone="1", status=EventRegistration.Status.PENDING_APPROVAL,
    )
    other_registration = EventRegistration.objects.create(
        event=other, name="Other guest", email="other@example.test", phone="1"
    )

    loaded = client_for(actor).get(detail_url(event))
    edited = client_for(actor).patch(
        detail_url(event), {"title": "Edited by organizer"}, format="json"
    )
    attended = client_for(actor).post(
        reverse(
            "admin-event-registration-mark-attended",
            kwargs={"pk": registration.pk},
        ),
        {},
        format="json",
    )
    approved = client_for(actor).post(
        reverse("admin-event-registration-approve", kwargs={"pk": pending.pk}),
        {},
        format="json",
    )

    assert loaded.status_code == 200
    assert edited.status_code == 200
    assert attended.status_code == 200
    assert approved.status_code == 200
    assert client_for(actor).get(detail_url(other)).status_code == 404
    assert client_for(actor).post(
        reverse(
            "admin-event-registration-mark-attended",
            kwargs={"pk": other_registration.pk},
        ),
        {},
        format="json",
    ).status_code == 404
    assert rbac.resolve_scope(actor) == set()
    assert not rbac.is_space_manager_identity(actor, venue.pk)
    assert not rbac.can(actor, rbac.Action.MANAGE_EVENTS, venue.pk)


@pytest.mark.parametrize("organizes,actions", [(False, ["manage_events"]), (True, [])])
def test_non_organizer_or_membership_without_action_cannot_edit(organizes, actions):
    venue, event = make_space(f"denied-{organizes}"), None
    event = make_event(venue)
    organization = make_org(f"denied-org-{organizes}")
    actor = make_user(f"denied-user-{organizes}")
    grant(organization, actor, actions)
    if organizes:
        EventOrganizer.objects.create(event=event, organization=organization)

    assert client_for(actor).patch(
        detail_url(event), {"title": "Denied"}, format="json"
    ).status_code == 404


def test_archived_venue_disables_organizer_authority():
    venue, event = make_space("archived-organizer-venue"), None
    event = make_event(venue)
    organization, actor = make_org("archived-organizer"), make_user("archived-editor")
    grant(organization, actor, [rbac.Action.MANAGE_EVENTS])
    EventOrganizer.objects.create(event=event, organization=organization)
    venue.archived_at = timezone.now()
    venue.save(update_fields=["archived_at"])

    assert client_for(actor).get(detail_url(event)).status_code == 404


@pytest.mark.parametrize("blocked_by", ["membership", "organization"])
def test_inactive_organization_authority_grants_nothing(blocked_by):
    venue, event = make_space(f"inactive-{blocked_by}-venue"), None
    event = make_event(venue)
    organization = make_org(f"inactive-{blocked_by}-org")
    actor = make_user(f"inactive-{blocked_by}-editor")
    membership = grant(organization, actor, [rbac.Action.MANAGE_EVENTS])
    EventOrganizer.objects.create(event=event, organization=organization)
    if blocked_by == "membership":
        membership.status = OrganizationMembership.Status.SUSPENDED
        membership.save(update_fields=["status"])
    else:
        organization.is_active = False
        organization.save(update_fields=["is_active"])

    assert client_for(actor).get(detail_url(event)).status_code == 404


def test_registration_notifications_fan_out_once_and_isolate_failure(monkeypatch):
    venue = make_space("notification-venue")
    spaces = [make_space(f"notification-{index}") for index in range(3)]
    event = make_event(venue)
    registration = EventRegistration.objects.create(
        event=event, name="Guest", email="guest@example.test", phone="1"
    )
    first, second = make_org("notification-first"), make_org("notification-second")
    EventOrganizer.objects.create(event=event, organization=first)
    EventOrganizer.objects.create(event=event, organization=second)
    for organization, makerspace in (
        (first, venue),
        (first, spaces[0]),
        (first, spaces[1]),
        (second, spaces[1]),
        (second, spaces[2]),
    ):
        link(organization, makerspace)

    staff = {space.pk: make_staff(space) for space in [venue, *spaces]}
    attempts = []
    original_emit = notification_envelopes.emit

    def emit(**kwargs):
        makerspace = kwargs["makerspace"]
        attempts.append(makerspace.pk)
        envelope = original_emit(**kwargs)
        if makerspace == spaces[1]:
            # Fail after writing so the next organizer also proves savepoint isolation.
            raise RuntimeError("isolated envelope failure")
        return envelope

    monkeypatch.setattr(notification_envelopes, "emit", emit)
    monkeypatch.setattr(notifications, "notify_lifecycle", lambda *a, **k: None)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *a: None)

    notifications.notify_event_lifecycle(
        event, "registration_created", registration.pk, sync=True
    )

    expected = {venue.pk, *(space.pk for space in spaces)}
    assert set(attempts) == expected
    assert len(attempts) == len(expected)
    envelopes = NotificationEnvelope.objects.filter(source_kind="events.lifecycle")
    assert set(envelopes.values_list("makerspace_id", "recipient_id")) == {
        (space_id, staff[space_id].pk) for space_id in expected - {spaces[1].pk}
    }
    assert envelopes.count() == len(expected) - 1
    assert set(envelopes.values_list("source_id", "audience", "event")) == {
        (f"r{registration.pk}", "staff", "registration_created")
    }


def test_serializers_expose_organizers_without_changing_the_host():
    venue, event = make_space("serializer-venue"), None
    event = make_event(venue)
    organizations = [make_org("alpha-org"), make_org("beta-org")]
    for organization in organizations:
        EventOrganizer.objects.create(event=event, organization=organization)
    event = Event.objects.prefetch_related("organizers__organization").get(pk=event.pk)

    public = PublicEventSerializer(event).data
    collaborative = CollaborativeEventSerializer(event).data
    expected = {
        (organization.slug, organization.name) for organization in organizations
    }

    assert {(row["slug"], row["name"]) for row in public["organizers"]} == expected
    assert {
        (row["slug"], row["name"]) for row in collaborative["organizers"]
    } == expected
    assert collaborative["host_name"] == venue.name
    assert collaborative["host_slug"] == venue.slug


def test_event_report_appends_attribution_without_multiplying_figures():
    venue, event = make_space("report-organizer-venue"), None
    event = make_event(venue)
    for slug in ("report-alpha", "report-beta"):
        EventOrganizer.objects.create(event=event, organization=make_org(slug))
    EventRegistration.objects.create(
        event=event, name="One", email="one@example.test", phone="1"
    )
    EventRegistration.objects.create(
        event=event,
        name="Two",
        email="two@example.test",
        phone="2",
        status=EventRegistration.Status.ATTENDED,
    )

    report = build_event_attendance(venue.pk)
    row = report.records[0]

    assert report.field_order[-1] == "organizers"
    assert (row["registrations"], row["confirmed"]) == (2, 2)
    assert row["organizers"] == "Report-Alpha (report-alpha); Report-Beta (report-beta)"


@pytest.mark.django_db(transaction=True)
def test_purge_uses_host_scope_and_preserves_global_organization_rows(monkeypatch):
    actor = make_user(
        "organizer-purge-root",
        role=User.Role.SUPERADMIN,
        is_staff=True,
        is_superuser=True,
    )
    venue, linked_space = make_space("purge-venue"), make_space("purge-org-link")
    event, organization = make_event(venue), make_org("purge-organization")
    member = make_user("purge-org-member")
    membership = grant(organization, member, [rbac.Action.MANAGE_EVENTS])
    link(organization, linked_space)
    organizer = EventOrganizer.objects.create(event=event, organization=organization)
    monkeypatch.setattr(lifecycle, "_delete_storage_keys", lambda keys: None)
    monkeypatch.setattr(lifecycle, "_delete_public_image_keys", lambda keys: None)

    lifecycle.purge(lifecycle.archive(linked_space, actor), actor)

    assert EventOrganizer.objects.filter(pk=organizer.pk).exists()
    assert Organization.objects.filter(pk=organization.pk).exists()
    assert OrganizationMembership.objects.filter(pk=membership.pk).exists()

    lifecycle.purge(lifecycle.archive(venue, actor), actor)

    assert not EventOrganizer.objects.filter(pk=organizer.pk).exists()
    assert Organization.objects.filter(pk=organization.pk).exists()
    assert OrganizationMembership.objects.filter(pk=membership.pk).exists()


def test_organized_events_are_discoverable_without_venue_authority():
    """Per-event authority needs a surface, or it is only reachable by guessing an id.

    The venue's own event list stays denied -- organizer authority confers nothing over the
    venue -- so this endpoint lists exactly the events the organizer predicate matches.
    """
    venue, home = make_space("organized-list-venue"), make_space("organized-list-home")
    organized = make_event(venue, "Organized")
    make_event(venue, "Someone else's")
    organization, actor = make_org("organized-list-org"), make_user("organized-list-user")
    link(organization, home)
    grant(organization, actor, [rbac.Action.MANAGE_EVENTS])
    EventOrganizer.objects.create(event=organized, organization=organization)

    # A second organization organizing the SAME event: the row must not be duplicated and
    # its registration counts must not double, which a join-based predicate would do.
    second_org = make_org("organized-list-org-two")
    link(second_org, home)
    grant(second_org, actor, [rbac.Action.MANAGE_EVENTS])
    EventOrganizer.objects.create(event=organized, organization=second_org)
    EventRegistration.objects.create(
        event=organized, name="Counted once", email="once@example.test", phone="1"
    )

    response = client_for(actor).get(reverse("admin-organized-event-list"))

    assert response.status_code == 200
    assert [row["id"] for row in response.data["results"]] == [organized.pk]
    counts = response.data["results"][0]["registration_counts"]
    assert counts["registered"] == 1, counts

    # The venue's own list is still refused: this surface adds discovery, not authority.
    venue_list = client_for(actor).get(
        reverse("admin-event-list-create", kwargs={"makerspace_id": venue.pk})
    )
    assert venue_list.status_code in (403, 404)


def test_a_deactivated_organization_stops_receiving_registration_notifications(monkeypatch):
    """is_active is a kill switch, and a registration notification carries member PII.

    Leaving the fan-out running after deactivation would keep sending a registrant's name to
    an organization that has been switched off.
    """
    venue, org_space = make_space("notify-venue"), make_space("notify-org-space")
    event = make_event(venue)
    organization = make_org("notify-org")
    link(organization, org_space)
    EventOrganizer.objects.create(event=event, organization=organization)
    registration = EventRegistration.objects.create(
        event=event, name="Notify guest", email="notify@example.test", phone="1"
    )

    venue_staff, organizer_staff = make_staff(venue), make_staff(org_space)
    monkeypatch.setattr(notifications, "notify_lifecycle", lambda *a, **k: None)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *a: None)
    envelopes = NotificationEnvelope.objects.filter(
        source_kind="events.lifecycle", source_id=f"r{registration.pk}", audience="staff",
    )
    notifications.notify_event_lifecycle(
        event, "registration_created", registration_id=registration.pk
    )
    assert set(envelopes.values_list("makerspace_id", "recipient_id")) == {
        (venue.pk, venue_staff.pk), (org_space.pk, organizer_staff.pk),
    }

    Organization.objects.filter(pk=organization.pk).update(is_active=False)
    # Lifecycle intents are keyed by source/revision/audience, so re-emitting the same
    # registration is idempotent; a NEW registration shows the venue still receives
    # while the deactivated organization's space does not.
    notifications.notify_event_lifecycle(
        event, "registration_created", registration_id=registration.pk
    )
    assert envelopes.filter(makerspace=org_space, recipient=organizer_staff).count() == 1
    assert envelopes.filter(makerspace=venue, recipient=venue_staff).count() == 1
    later = EventRegistration.objects.create(
        event=event, name="Later guest", email="later@example.test", phone="2"
    )
    notifications.notify_event_lifecycle(
        event, "registration_created", registration_id=later.pk
    )
    assert set(NotificationEnvelope.objects.filter(
        source_kind="events.lifecycle", source_id=f"r{later.pk}", audience="staff",
    ).values_list("makerspace_id", "recipient_id")) == {(venue.pk, venue_staff.pk)}


@pytest.mark.django_db(transaction=True)
def test_reciprocal_organizer_workers_lock_all_fences_before_the_first_makerspace(monkeypatch, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    settings.PII_KEY_BROKER = "local"
    settings.PII_MASTER_KEY = Fernet.generate_key().decode()
    first, second = make_space("ordered-first"), make_space("ordered-second")
    staff = {space.pk: make_staff(space).pk for space in (first, second)}
    monkeypatch.setattr(notifications, "notify_lifecycle", lambda *args, **kwargs: None)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    for venue, organizer_space in ((second, first), (first, second)):
        settings.PII_ENCRYPTION_ENABLED = False
        event = make_event(venue)
        organization = make_org(f"organizer-{venue.pk}")
        EventOrganizer.objects.create(event=event, organization=organization)
        link(organization, organizer_space)
        registration = EventRegistration.objects.create(event=event, name="Guest", email="guest@example.test", phone="1")
        job = fanout_jobs.enqueue_job(venue, "apps.events.notifications.notify_event_lifecycle",
            (event, "registration_created", registration.pk), {}, feature="events", event="registration_created",
            key=f"ordered-{event.pk}")
        settings.PII_ENCRYPTION_ENABLED = True
        with track_lock_order(pii=True) as traces:
            assert fanout_jobs.run(job) is True
        assert any(trace[:4] == [(0, "pii_global"), (0, f"pii_tenant:{first.pk}"),
                                 (0, f"pii_tenant:{second.pk}"), (2, Makerspace._meta.db_table)]
                   for trace in traces)
        rows = NotificationEnvelope.objects.filter(
            source_kind="events.lifecycle", source_id=f"r{registration.pk}", event="registration_created",
        )
        assert set(rows.values_list("makerspace_id", "recipient_id", "audience")) == {
            (space_id, user_id, "staff") for space_id, user_id in staff.items()
        }


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("start", ["inline", "inline_encrypted", "dropped_callback", "admission_failure",
                                  "frozen_destination", "key_broker_failure", "personal_persistence_failure"])
def test_registration_fanout_reopens_event_admission(monkeypatch, settings, start):
    from contextlib import nullcontext

    from django.db import transaction

    from apps.audit.models import AuditLog
    from apps.encryption.brokers.local import LocalMasterKeyBroker
    from apps.encryption.crypto import PiiKeyUnavailable
    from apps.encryption.events_admission import EventsAdmissionRequired
    from apps.integrations.models_cutover import NotificationCutover
    from apps.integrations.notification_tasks import sweep_notification_outbox
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from tests.encryption.conftest import enabled_encryption
    from tests.events.checkin_helpers import make_member

    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.NOTIFICATION_FANOUT_VIA_CELERY = False
    settings.PII_ENCRYPTION_ENABLED = False
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "canonical", "sending_enabled": True, "activated_at": timezone.now(),
    })
    venue, partner = make_space("recover-fanout-venue"), make_space("recover-fanout-partner")
    event = make_event(venue)
    org = make_org("recover-fanout-organizer")
    EventOrganizer.objects.create(event=event, organization=org)
    link(org, partner)
    expected = {(space.pk, make_staff(space).pk) for space in (venue, partner)}
    member = make_member(venue)
    url = reverse("public-event-register", kwargs={"makerspace_slug": venue.slug, "public_token": event.public_token})
    rendered_rooms = set()
    schedule_room = notifications.notify_lifecycle

    def capture_room(space, *, build, **kwargs):
        assert build().context["registration"].name == "Ada Lovelace"
        rendered_rooms.add(space.pk)
        if start in {"inline_encrypted", "key_broker_failure", "personal_persistence_failure"}:
            return schedule_room(space, build=build, **kwargs)

    monkeypatch.setattr(notifications, "notify_lifecycle", capture_room)
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    monkeypatch.setattr("apps.integrations.notification_legacy.dispatch", lambda *args, **kwargs: None)
    encrypted = start in {"inline_encrypted", "key_broker_failure", "personal_persistence_failure"}
    encryption = enabled_encryption() if encrypted else nullcontext()
    with encryption:
        gate = None
        with monkeypatch.context() as dropped:
            if start == "dropped_callback":
                dropped.setattr(transaction, "on_commit", lambda *args, **kwargs: None)
            elif start == "admission_failure":
                staff_envelopes = notification_envelopes.staff_envelopes

                def refuse_partner(space, *args):
                    if space.pk == partner.pk:
                        raise EventsAdmissionRequired()
                    return staff_envelopes(space, *args)

                dropped.setattr(notification_envelopes, "staff_envelopes", refuse_partner)
            elif start == "frozen_destination":
                gate = SourceMigrationGate.objects.create(makerspace=partner,
                    state=SourceMigrationGate.State.QUIESCED, purpose=SourceMigrationGate.Purpose.COPY_CAPTURE,
                    owner_id=SourceMigrationGate.new_owner_id(), heartbeat_at=timezone.now(),
                    lease_expires_at=timezone.now() + timedelta(minutes=5))
            elif start == "key_broker_failure":
                create_dek = LocalMasterKeyBroker.create_dek

                def fail_partner(broker, makerspace_id, version):
                    if makerspace_id == partner.pk:
                        raise PiiKeyUnavailable()
                    return create_dek(broker, makerspace_id, version)

                dropped.setattr(LocalMasterKeyBroker, "create_dek", fail_partner)
            elif start == "personal_persistence_failure":
                emit = notification_envelopes.emit

                def fail_partner_envelope(**kwargs):
                    if kwargs["makerspace"].pk == partner.pk:
                        raise PiiKeyUnavailable()
                    return emit(**kwargs)

                dropped.setattr(notification_envelopes, "emit", fail_partner_envelope)
            response = client_for(member).post(url, {}, format="json")

        registration = EventRegistration.objects.get(event=event, member=member)
        assert (response.status_code, response.data) == (
            201, {"registration_id": registration.pk, "status": "registered"},
        )
        assert AuditLog.objects.filter(makerspace=venue, action="event.registration_created",
                                       meta__registration_id=registration.pk).count() == 1
        notices = NotificationEnvelope.objects.filter(source_kind="events.lifecycle", source_id=f"r{registration.pk}",
                                                       event="registration_created", audience="staff")
        shell = NotificationEnvelope.objects.get(makerspace=venue, source_kind=fanout_jobs.LEGACY_KIND,
                                                 subject_id=str(event.pk), context__has_key="fanout")
        rooms = NotificationEnvelope.objects.filter(source_kind=fanout_jobs.LEGACY_KIND,
                                                     event="registration_created", context__has_key="occurred_at")
        errors = {"admission_failure": "EventsAdmissionRequired", "frozen_destination": "SourceMigrationGateClosed",
                  "key_broker_failure": "PiiKeyUnavailable", "personal_persistence_failure": "PiiKeyUnavailable"}
        if start == "dropped_callback" or start in errors:
            if start == "frozen_destination":
                assert list(notices.values_list("makerspace_id", flat=True)) == [venue.pk]
                assert (shell.context["fanout"]["attempts"], shell.context["fanout"]["destinations"]) == (0, {
                    str(venue.pk): {"state": "complete"},
                    str(partner.pk): {"state": "retry", "reason": "tenant_migration_quiesced"},
                })
            else:
                assert notices.count() == rooms.count() == 0
            expected_state = "queued" if start == "dropped_callback" else "failed"
            assert (shell.context["fanout"]["state"], shell.processed_at) == (expected_state, None)
            if start in errors:
                assert shell.context["fanout"]["error"] == errors[start]
                NotificationEnvelope.objects.filter(pk=shell.pk).update(available_at=timezone.now())
        if gate is not None:
            gate.delete()

        sweep_notification_outbox()
        sweep_notification_outbox()

        if encrypted:
            from apps.encryption.crypto import is_envelope

            bodies = rooms.values_list("makerspace_id", "message_body")
            assert {(space_id, is_envelope(body)) for space_id, body in bodies} == {(venue.pk, True), (partner.pk, True)}

    assert set(notices.values_list("makerspace_id", "recipient_id")) == expected
    assert notices.count() == len(expected)
    assert rendered_rooms == {venue.pk, partner.pk}
    shell.refresh_from_db()
    assert (shell.context["fanout"]["state"], shell.context["fanout"]["attempts"]) == (
        "done", 2 if start in errors and start != "frozen_destination" else 1,
    )
    assert shell.processed_at is not None


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("removed", ["migrated_out", "purged"])
def test_retired_registration_destination_does_not_block_active_rooms(monkeypatch, settings, removed):
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.NOTIFICATION_FANOUT_VIA_CELERY = True
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    venue, destination, organizer = (make_space(f"retire-destination-{name}") for name in ("host", "via", "org"))
    target_id = destination.pk
    event = make_event(venue)
    organization = make_org("retire-destination-organizer")
    EventOrganizer.objects.create(event=event, organization=organization)
    link(organization, organizer)
    member = make_user("retired-destination-registrant")
    registration = EventRegistration.objects.create(
        event=event, member=member, name="Guest", email=member.email, phone="1",
        registered_via_makerspace=destination,
    )
    expected_staff = {(space.pk, make_staff(space).pk) for space in (venue, organizer)}
    notifications.notify_event_lifecycle(event, "registration_created", registration.pk)
    job = NotificationEnvelope.objects.get(makerspace=venue, context__has_key="fanout", subject_id=str(event.pk))
    assert job.context["fanout"]["state"] == "queued"
    if removed == "migrated_out":
        now = timezone.now()
        SourceMigrationGate.objects.create(
            makerspace=destination, state=SourceMigrationGate.State.MIGRATED_OUT,
            owner_id=SourceMigrationGate.new_owner_id(), heartbeat_at=now, lease_expires_at=now + timedelta(minutes=5),
        )
        Makerspace.objects.filter(pk=target_id).update(archived_at=now)
        reason = "migrated_out"
    else:
        from django.db import connection, transaction
        from apps.encryption.models import PiiMakerspaceWriteFence

        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.allow_immutable_delete = 'on'")
            # As a purge does: the space row before the rows that hang on it.
            list(Makerspace.objects.select_for_update().filter(pk=destination.pk).values_list("pk", flat=True))
            PiiMakerspaceWriteFence.objects.filter(makerspace=destination).delete()
            destination.delete()
        reason = "destination_missing"

    assert fanout_jobs.run(job) is True
    job.refresh_from_db()
    assert (job.context["fanout"]["state"], job.context["fanout"]["attempts"]) == ("done", 1)
    assert job.context["fanout"]["destinations"] == {
        str(venue.pk): {"state": "complete"},
        str(organizer.pk): {"state": "complete"},
        str(target_id): {"state": "retired", "reason": reason},
    }
    assert job.processed_at is not None
    personal = NotificationEnvelope.objects.filter(source_kind="events.lifecycle", source_id=f"r{registration.pk}")
    assert set(personal.values_list("makerspace_id", "recipient_id")) == expected_staff
    rooms = NotificationEnvelope.objects.filter(event="registration_created", context__has_key="occurred_at")
    assert sorted(rooms.values_list("makerspace_id", flat=True)) == sorted([venue.pk, organizer.pk])
    assert fanout_jobs.run(job) is False


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("legacy_ordinal", [False, True])
def test_room_replay_after_adding_lower_pk_organizer(monkeypatch, settings, legacy_ordinal):
    from itertools import count
    from uuid import NAMESPACE_URL, uuid5

    from apps.integrations.models import NotificationDeliveryLog, NotificationDeliveryStatus, NotificationPreference
    from apps.integrations.models_cutover import NotificationCutover

    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    NotificationCutover.objects.update_or_create(pk=1, defaults={
        "route": "canonical", "sending_enabled": True, "activated_at": timezone.now(),
    })
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    venue, added, original = (make_space(f"room-replay-{name}") for name in ("venue", "added", "original"))
    for space in (venue, added, original):
        space.enabled_modules = sorted({*space.enabled_modules, "events", "telegram"})
        space.set_telegram_bot_token("test-token")
        space.telegram_group_chat_id = f"-100{space.pk}"
        space.save()
        NotificationPreference.objects.create(makerspace=space, feature="events", channel="telegram", enabled=True)
    monkeypatch.setattr("apps.integrations.telegram.send_message", lambda *args, **kwargs: True)
    event = make_event(venue)
    organization = make_org("room-replay-organizer")
    EventOrganizer.objects.create(event=event, organization=organization)
    link(organization, original)
    registration = EventRegistration.objects.create(event=event, name="Guest", email="guest@example.test", phone="1")
    job = fanout_jobs.enqueue_job(
        venue, "apps.events.notifications.notify_event_lifecycle", (event, "registration_created", registration.pk),
        {"sync": True}, feature="events", event="registration_created", key=f"room-replay-{event.pk}",
    )
    room_rows = NotificationEnvelope.objects.filter(event="registration_created", context__has_key="occurred_at")
    sent = NotificationDeliveryLog.objects.filter(feature="events", event="registration_created", channel="telegram")
    with monkeypatch.context() as first_attempt:
        if legacy_ordinal:
            ordinal = count(1)
            first_attempt.setattr(fanout_jobs, "stable_event_key", lambda _destination_id: uuid5(
                NAMESPACE_URL, f"spaceworks:fanout:{job.pk}:{next(ordinal)}",
            ))
        assert fanout_jobs.run(job) is True
    before = room_rows.get(makerspace=original)
    assert before.processed_at is not None
    assert list(sent.filter(makerspace=original).values_list("status", "error")) == [
        (NotificationDeliveryStatus.SENT, ""),
    ]
    job.refresh_from_db()
    # Reconstruct a retained job from when room dispatch and job completion committed separately.
    assert job.context["fanout"]["state"] == "done" and job.processed_at is not None
    job.context["fanout"].pop("destinations")
    job.context["fanout"].update(state="started", started_at=(timezone.now() - 2 * fanout_jobs.STALE_START).isoformat())
    job.processed_at = None
    job.save(update_fields=["context", "processed_at"])
    assert added.pk < original.pk
    link(organization, added)

    assert fanout_jobs.run(job) is True
    assert room_rows.get(makerspace=original).pk == before.pk
    assert sorted(room_rows.values_list("makerspace_id", flat=True)) == sorted([venue.pk, added.pk, original.pk])
    assert sorted(sent.values_list("makerspace_id", "status", "error", "payload__registration_id")) == sorted(
        (space.pk, NotificationDeliveryStatus.SENT, "", registration.pk) for space in (venue, added, original)
    )


@pytest.mark.django_db(transaction=True)
def test_newly_paused_room_retries_after_the_destination_lock(monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.NOTIFICATION_FANOUT_VIA_CELERY = True
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *args: None)
    venue, partner = make_space("pause-race-venue"), make_space("pause-race-partner")
    event = make_event(venue)
    organization = make_org("pause-race-organizer")
    EventOrganizer.objects.create(event=event, organization=organization)
    link(organization, partner)
    member = make_user("pause-race-member")
    registration = EventRegistration.objects.create(event=event, member=member, name="Registrant",
                                                    email=member.email, phone="1")
    notifications.notify_event_lifecycle(event, "registration_created", registration.pk)
    job = NotificationEnvelope.objects.get(context__has_key="fanout", subject_id=str(event.pk), makerspace=venue)

    original = notifications.lock_makerspace_rows

    def pause_before_lock(ids, **kwargs):
        assert partner.pk in ids
        enter_pii_fence(ids)  # the privacy fences come before any space row, including this stand-in for a pause
        # One connection plays both sides, so the stand-in takes the space rows in the lock order first.
        list(Makerspace.objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("pk").values_list("pk", flat=True))
        Makerspace.objects.filter(pk=partner.pk).update(lifecycle_state=Makerspace.LifecycleState.SUSPENDED)
        return original(ids, **kwargs)

    with monkeypatch.context() as pausing:
        pausing.setattr(notifications, "lock_makerspace_rows", pause_before_lock)
        assert fanout_jobs.run(job) is False
    job.refresh_from_db()
    state = job.context["fanout"]
    assert (state["state"], state["attempts"], state["destinations"]) == ("failed", 0, {
        str(venue.pk): {"state": "complete"},
        str(partner.pk): {"state": "retry", "reason": "space_suspended"},
    })
    rooms = NotificationEnvelope.objects.filter(event="registration_created", context__has_key="occurred_at")
    assert list(rooms.values_list("makerspace_id", flat=True)) == [venue.pk]

    Makerspace.objects.filter(pk=partner.pk).update(lifecycle_state=Makerspace.LifecycleState.ACTIVE)
    assert fanout_jobs.run(job) is True
    job.refresh_from_db()
    assert job.context["fanout"]["destinations"][str(partner.pk)] == {"state": "complete"}
    assert sorted(rooms.values_list("makerspace_id", flat=True)) == sorted([venue.pk, partner.pk])
