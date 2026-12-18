from datetime import timedelta
from io import BytesIO
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.audit.models import AuditLog
from apps.events import tasks
from apps.events.certificates.signatory_commands import save_signatory, set_approval_required
from apps.events.models import Event, EventIdCard, EventSeries
from apps.events.models_broadcasts import EventBroadcast
from apps.events.models_website import EventPage
from apps.events.programme import broadcast_schedule
from apps.events.services_certificate_templates import save_template
from apps.events.services_station import STATION_COOKIE_NAME
from apps.events.staged_forms import upload_jobs, upload_workflow
from apps.events.staged_forms.tasks import reconcile_event
from apps.events.staged_forms.upload_models import StageFormAsset
from apps.events.website_asset_cleanup import collect_unattached
from apps.makerspaces.models_station_leases import StationSessionRevocation
from tests.events.checkin_helpers import client_for, make_event, make_member, make_space, make_staff, register
from tests.events.lane_d_helpers import fixture as broadcast_world
from tests.events.programme.communications.test_broadcast_schedule import command, composer, confirm, create_preview
from tests.events.staged_forms.conftest import stage_env  # noqa: F401
from tests.events.staged_forms.test_uploads import create_file, stage_upload  # noqa: F401
from tests.events.test_event_checkin_station import (
    STATION_HEADERS, enable_offline, rotate_station, start_station, station_url,
)
from tests.events.test_event_checkin_station import station_settings  # noqa: F401
from tests.idcards_best.certs.test_c4_signatories import _world as certificate_world, signed_document
from tests.l3_local.helpers import client as card_client
from tests.lock_order_tracker import assert_parent_order, track_lock_order
from tests.parity_0120.e_b2.helpers import live_event, publish_badge, register as register_card_holder
from tests.parity_0120.e_b5.helpers import attach_series, world as series_world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def test_station_logout_locks_makerspace_before_occurrence(station_settings):
    space = make_space("lock-order-station")
    enable_offline(space)
    event = make_event(space)
    attach_series(event, space)
    payload = rotate_station(event, make_staff(space))
    client, started = start_station(payload)
    assert started.status_code == 204
    cookie = client.cookies[STATION_COOKIE_NAME].value

    url = station_url("event-check-in-station-session", payload["public_token"])
    with track_lock_order() as traces:
        response = client.delete(url, **STATION_HEADERS)
    assert (response.status_code, response.content) == (204, b"")
    assert_parent_order(traces, EventSeries, Event)
    assert StationSessionRevocation.objects.count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="event.station_session_ended").count() == 1
    client.cookies[STATION_COOKIE_NAME] = cookie
    replay = client.get(url, **STATION_HEADERS)
    assert (replay.status_code, replay.data["code"]) == (403, "permission_denied")


def test_stage_reconciliation_and_validation_share_command_order(stage_upload):
    env, definition, assignment, _ = stage_upload
    attach_series(env.event, env.space)

    with track_lock_order() as traces:
        assert reconcile_event(env.event.pk) == 1
    assert_parent_order(traces, EventSeries, Event)

    buffer = BytesIO()
    Image.new("RGB", (2, 2)).save(buffer, format="PNG")
    content = buffer.getvalue()
    assignment.refresh_from_db()
    created = create_file(env, definition, assignment, size=len(content))
    upload_workflow.complete(event_id=env.event.pk, stage_form_id=definition.pk, actor=env.owner,
        asset_id=created["asset_id"], data={"operation_id": uuid4(), "expected_version": 1, "generation": 1})

    class Storage:
        def read_uploaded(self, asset):
            return content, "staging-version"

        def promote_bytes(self, asset, actual, digest):
            assert actual == content
            return "final-version"

    with track_lock_order() as traces:
        assert upload_jobs.validate_asset(created["asset_id"], store=Storage()) == "ready"
    assert_parent_order(traces, EventSeries, Event)
    asset = StageFormAsset.objects.get(pk=created["asset_id"])
    assert (asset.state, asset.error_code, asset.final_version_id) == ("ready", "", "final-version")


def test_series_extension_allowlist_and_website_cleanup_follow_parent_order(monkeypatch):
    space, event, staff = series_world("lock-order-series", "events.invites", "events.series_invites")
    series = attach_series(event, space)

    def fail_materialization(locked, **kwargs):
        assert locked.pk == series.pk
        raise ValueError("Invalid legacy recurrence")

    monkeypatch.setattr(tasks, "_materialize_locked", fail_materialization)
    monkeypatch.setattr(tasks, "notify_series_lifecycle", lambda *args: None)
    with track_lock_order() as traces:
        tasks.extend_published_series()
    assert_parent_order(traces, EventSeries)
    assert len(traces) == 2
    series.refresh_from_db()
    assert series.last_generation_error_code == "ValueError"

    url = reverse("admin-event-series-invites", args=[series.pk])
    with track_lock_order() as traces:
        response = client_for(staff).post(url, {"emails": ["guest@example.test"]}, format="json")
    assert (response.status_code, response.data.get("code")) == (201, None), response.data
    assert len(response.data["created"]) == 1
    assert_parent_order(traces, EventSeries)

    page = EventPage.objects.create(makerspace=space, event=event)
    with track_lock_order() as traces:
        assert collect_unattached(page.pk) == 0
    assert_parent_order(traces, EventSeries, Event)
    assert EventPage.objects.get(pk=page.pk).revision == page.revision


def test_badges_signatory_approval_and_scheduled_release_lock_makerspace_first(monkeypatch):
    space = make_space("lock-order-badges")
    event = make_event(space)
    staff = make_staff(space, "lock-order-badges-staff")
    registration = register(event, make_member(space, "lock-order-badges-member"))
    api = client_for(staff)
    template_url = reverse("admin-event-badge-template", kwargs={"pk": event.pk})
    template = api.get(template_url)
    assert (template.status_code, template.data.get("code")) == (200, None)
    with track_lock_order() as traces:
        response = api.put(template_url, template.data, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    assert_parent_order(traces, Event)

    monkeypatch.setattr("apps.events.views_badges.render_badges_pdf", lambda *args, **kwargs: b"%PDF-1.4")
    with track_lock_order() as traces:
        response = api.post(reverse("admin-event-badges-pdf", kwargs={"pk": event.pk}),
                            {"registration_ids": [registration.pk]}, format="json")
    assert (response.status_code, response["Content-Type"]) == (200, "application/pdf")
    assert_parent_order(traces, Event)

    space, event, staff, director = certificate_world("lock-order-certificate")
    signatory = save_signatory(event, actor=staff, slot=1, name="Director", title="Director", member_id=director.pk)
    set_approval_required(event, actor=staff, required=True)
    revision = save_template(event, actor=staff, parameters=signed_document())
    url = reverse("events-programme-member-certificate-approve",
                  kwargs={"makerspace_id": space.pk, "signatory_id": signatory.pk})
    with track_lock_order() as traces:
        response = client_for(director).post(url, {"template_revision_id": revision.pk}, format="json")
    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    assert signatory.approvals.get(template_revision=revision).pk == response.data["id"]
    assert_parent_order(traces, Event)

    space, staff, _, event, _ = broadcast_world(monkeypatch)
    attach_series(event, space)
    campaign = composer(event, staff)
    campaign = broadcast_schedule.schedule(campaign, staff, confirm(create_preview(campaign, staff, command())))
    EventBroadcast.objects.filter(pk=campaign.pk).update(available_at=timezone.now() - timedelta(seconds=1))
    monkeypatch.setattr(broadcast_schedule, "enqueue", lambda *args: None)
    with track_lock_order() as traces:
        broadcast_schedule.release_due(campaign.pk)
    assert_parent_order(traces, EventSeries, Event)
    campaign.refresh_from_db()
    assert campaign.status == "queued"
    assert AuditLog.objects.filter(makerspace=space, action="event.broadcast.queued", target_id=str(campaign.pk)).count() == 1


def test_event_id_card_issue_locks_makerspace_before_occurrence():
    space, event, manager = live_event("lock-order-event-card")
    attach_series(event, space)
    publish_badge(space, event, manager)
    _, registration = register_card_holder(space, event)

    with track_lock_order() as traces:
        response = card_client(manager).post(reverse("admin-event-id-cards", args=[event.pk]), {}, format="json")
    assert (response.status_code, response.json()) == (200, {"issued": 1, "revoked": 0}), response.content
    assert_parent_order(traces, EventSeries, Event)
    assert EventIdCard.objects.get(registration=registration).status == EventIdCard.Status.ACTIVE
