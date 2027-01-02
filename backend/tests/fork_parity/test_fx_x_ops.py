"""Operational regressions for bookings, cards, displays and device administration."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from uuid import uuid4

import pytest
from django.db import close_old_connections, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from tests.modules.switch_matrix_object_helpers import response_pair


pytestmark = pytest.mark.django_db


def _fail(*_args, **_kwargs):
    raise RuntimeError("injected failure")


def _audit(space, action):
    return AuditLog.objects.filter(makerspace=space, action=action)


def _booking_window():
    start = (timezone.now() + timedelta(days=3)).replace(microsecond=0)
    return {"starts_at": start.isoformat(), "ends_at": (start + timedelta(hours=1)).isoformat()}


@pytest.mark.parametrize("keyed", [False, True])
def test_sf15_public_pending_booking_reuses_original(keyed):
    from apps.bookings.models import BookableSpace, Booking
    from tests.bookings.test_member_booking_api import setup

    space, room, _, client = setup("sf15-public", is_public=True)
    room.approval_mode = BookableSpace.ApprovalMode.APPROVE
    room.save(update_fields=["approval_mode"])
    endpoint = reverse("public-booking-submit", kwargs={"makerspace_slug": space.slug, "public_token": room.public_token})
    headers = {"HTTP_IDEMPOTENCY_KEY": "booking-request"} if keyed else {}
    body = _booking_window()
    first = client.post(endpoint, body, format="json", **headers)
    again = client.post(endpoint, body, format="json", **headers)
    assert response_pair(first) == (201, None)
    assert response_pair(again) == (201, None)
    assert first.data["public_token"] == again.data["public_token"]
    assert Booking.objects.filter(space=room, status="pending").count() == 1
    assert _audit(space, "booking.created").count() == 1
    if keyed:
        changed = client.post(endpoint, {**body, "custom_answers": {"topic": "Different booking"}}, format="json", **headers)
        assert response_pair(changed) == (409, "idempotency_key_reused")


def test_sf15_pending_series_replays_occurrences_and_audit():
    from apps.bookings.models import BookableSpace, Booking
    from tests.bookings.test_recurring_bookings import world
    from tests.return_helpers import authenticated_client

    space, room, member, staff = world("sf15-series")
    room.approval_mode = BookableSpace.ApprovalMode.APPROVE
    room.save(update_fields=["approval_mode"])
    endpoint = reverse("admin-recurring-bookings", args=[room.pk])
    body = {"member_id": member.pk, "count": 3, **_booking_window()}
    client = authenticated_client(staff)
    first = client.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="weekly-series")
    again = client.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="weekly-series")
    assert response_pair(first) == response_pair(again) == (200, None)
    assert first.data == again.data
    assert [row["status"] for row in first.data["occurrences"]] == ["pending"] * 3
    assert Booking.objects.filter(space=room).count() == 3
    assert _audit(space, "booking.created").count() == 3
    assert _audit(space, "booking.recurrence_created").count() == 1


@pytest.mark.django_db(transaction=True)
def test_sf16_booking_invite_links_survive_dispatch_failure(monkeypatch):
    from apps.bookings.models_staff_grants import BookingSpaceStaffGrantInvite
    from tests.accounts.reauth_helpers import force_recent_authenticate
    from tests.bookings.route_support_cx11b_g1 import Route, world

    w = world(Route("admin-booking-staff-invites"), native=False)
    w.tenant.enabled_features = sorted(set(w.tenant.enabled_features) | {"bookings.staff_grants"})
    w.tenant.save(update_fields=["enabled_features"])
    force_recent_authenticate(w.client, w.actor)
    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email", _fail)
    monkeypatch.setattr("apps.integrations.invite_chat.dispatch_invite_chat", Mock())
    response = w.client.post(reverse("admin-booking-staff-invites", args=[w.room.pk]),
        {"permissions": ["manage_reservations"], "email": w.member.email, "send_email": True}, format="json")
    assert response_pair(response) == (201, None)
    assert response.data["email_sent"] is False
    row = BookingSpaceStaffGrantInvite.objects.get(pk=response.data["id"])
    from apps.makerspaces.resource_grants_services import credential_digest
    assert row.token_digest == credential_digest(response.data["token"], namespace="bookings", purpose="invite")
    failure = _audit(w.tenant, "booking.staff_grant_email_failed").get()
    assert failure.meta == {"invite_id": row.pk}


@pytest.mark.django_db(transaction=True)
def test_booking_invite_token_arrives_when_the_space_closes_before_the_mail(monkeypatch):
    """The token is shown once: an audit refused after the commit must not turn the answer into an error."""
    from apps.bookings.models_staff_grants import BookingSpaceStaffGrantInvite
    from apps.makerspaces.models import Makerspace
    from tests.accounts.reauth_helpers import force_recent_authenticate
    from tests.bookings.route_support_cx11b_g1 import Route, world

    w = world(Route("admin-booking-staff-invites"), native=False)
    w.tenant.enabled_features = sorted(set(w.tenant.enabled_features) | {"bookings.staff_grants"})
    w.tenant.save(update_fields=["enabled_features"])
    force_recent_authenticate(w.client, w.actor)

    def close_then_fail(*_args, **_kwargs):
        # Another process closes the space: the driver's own cursor, so the write is not counted as this request's.
        with connection.connection.cursor() as cursor:
            cursor.execute(f"UPDATE {Makerspace._meta.db_table} SET archived_at = now() WHERE id = %s", [w.tenant.pk])
        raise RuntimeError("injected failure")

    monkeypatch.setattr("apps.integrations.dispatch_outbox.dispatch_email", close_then_fail)
    response = w.client.post(reverse("admin-booking-staff-invites", args=[w.room.pk]),
        {"permissions": ["manage_reservations"], "email": w.member.email, "send_email": True}, format="json")
    assert response_pair(response) == (201, None)
    assert response.data["email_sent"] is False and response.data["token"]
    assert BookingSpaceStaffGrantInvite.objects.filter(pk=response.data["id"]).exists()
    assert not _audit(w.tenant, "booking.staff_grant_email_failed").exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("capacity", [1, 2])
def test_sf17_staff_card_auto_issue_serializes_numbering_and_quota(capacity, settings):
    from apps.card_designs import staff_card_services
    from apps.card_designs.models import StaffCard
    from tests.parity_0120.o_b4b.test_staff_cards import _space, _staff

    settings.MANAGED_PLANS_ENABLED = False
    space = _space("sf17-staff")
    space.resource_limit_overrides = {staff_card_services.QUOTA: capacity}
    space.save(update_fields=["resource_limit_overrides"])
    memberships = [_staff(space, name=f"sf17-user-{index}")[1] for index in range(2)]
    ready = Barrier(2)

    def issue(row):
        close_old_connections()
        try:
            ready.wait(timeout=10)
            card = staff_card_services.auto_issue(row)
            return card.card_number if card else None
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        numbers = list(pool.map(issue, memberships, timeout=20))
    assert sorted(number for number in numbers if number is not None) == list(range(1, capacity + 1))
    assert StaffCard.objects.filter(makerspace=space).count() == capacity
    assert _audit(space, "staff_card.auto_issue_skipped").count() == 2 - capacity


def _wallet_pass(space, card, serial, *, platform="apple"):
    from apps.card_designs.models import WalletPass

    now = timezone.now()
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform=platform, serial=serial,
                                    auth_token_digest="digest", content_digest="old", generation=5, voided_at=now)
    WalletPass.objects.filter(pk=row.pk).update(last_updated_at=now - timedelta(minutes=2))
    return row


def test_sf18_apns_failure_keeps_voided_pass_retryable(monkeypatch):
    from apps.card_designs.wallet import apple_push, service
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("sf18-wallet")
    row = _wallet_pass(w.space, w.mc, "sf18-apple")
    row.devices.create(device_digest="one", push_token="token-one")
    row.devices.create(device_digest="two", push_token="token-two")
    monkeypatch.setattr(apple_push, "apple_for", lambda *_: SimpleNamespace(
        cert_pem=b"test certificate", key_pem=b"test key", pass_type_id="pass.example.test"))
    monkeypatch.setattr(service, "pass_content", lambda *_: {"standing": "revoked"})
    push = Mock(side_effect=[SimpleNamespace(status_code=status) for status in (200, 500, 200, 200)])
    http = Mock()
    http.return_value.__enter__ = Mock(return_value=SimpleNamespace(post=push))
    http.return_value.__exit__ = Mock(return_value=False)
    monkeypatch.setattr("httpx.Client", http)
    assert service.sweep_changed(limit=1) == 0
    row.refresh_from_db()
    assert row.generation == 6 and row.content_digest != "old"  # published before the push
    assert _audit(w.space, "wallet_pass.push_failed").get().meta == {
        "pass_id": row.pk, "platform": "apple", "attempts": 1, "gave_up": False, "void_open": False}
    assert service.sweep_changed(limit=1) == 1
    row.refresh_from_db()
    assert row.generation == 6
    assert push.call_count == 3  # only the device that had not been reached


def test_sf19_failed_wallet_pass_does_not_block_next_row(monkeypatch):
    from apps.card_designs.models import WalletPass
    from apps.card_designs.wallet import google, service
    from tests.card_designs.flow_cd_world import rich_world
    from tests.l3_local.helpers import issue, member

    w = rich_world("sf19-wallet")
    poison = _wallet_pass(w.space, w.mc, "sf19-poison", platform="google")
    healthy = _wallet_pass(w.space, issue(w.space, member(w.space, "healthy")[1], w.sm), "sf19-healthy", platform="google")
    WalletPass.objects.filter(pk=poison.pk).update(last_updated_at=timezone.now() - timedelta(days=1))
    monkeypatch.setattr(service, "pass_content", lambda *_: {"standing": "revoked"})
    monkeypatch.setattr(google, "push_update", lambda row, _content: row.pk == healthy.pk)
    assert service.sweep_changed(limit=1) == 0
    assert service.sweep_changed(limit=1) == 1
    healthy.refresh_from_db()
    assert healthy.generation == 6


def test_sf20_artwork_finalize_retries_storage_error_without_double_charge(monkeypatch, django_capture_on_commit_callbacks):
    from apps.card_designs import assets, storage
    from apps.card_designs.models import CardDesignAsset
    from apps.evidence.storage import StorageUnavailable
    from tests.l3_local.helpers import card_space, manager

    space = card_space("sf20-assets")
    actor = manager(space)
    row = CardDesignAsset.objects.create(makerspace=space, asset_id=uuid4(), kind="image", content_type="image/png",
                                         object_key=f"card-assets/{space.pk}/example")
    monkeypatch.setattr(assets, "take_staging", Mock(return_value=b"staged"))
    monkeypatch.setattr(assets, "normalise", Mock(return_value=(b"png", 1, 1, "#808080")))
    charge = Mock()
    monkeypatch.setattr(assets, "charge_upload", charge)
    monkeypatch.setattr(assets, "put_bytes", Mock(side_effect=[StorageUnavailable(), None]))
    remove = Mock()
    monkeypatch.setattr(storage, "delete_quietly", remove)
    with pytest.raises(StorageUnavailable):
        assets.finalize(actor, space, row.asset_id)
    assert not remove.called
    with django_capture_on_commit_callbacks(execute=True):
        assert assets.finalize(actor, space, row.asset_id).ready
        assert assets.finalize(actor, space, row.asset_id).ready
    assert charge.call_count == 1  # after the bytes are stored, so a failed write charges nothing
    remove.assert_called_once_with(f"staging/{row.object_key}")
    assert _audit(space, "card_design.image_uploaded").get().meta == {
        "kind": "image", "asset_id": str(row.asset_id), "size_bytes": 3,
    }


def test_sf21_sibling_space_renders_organization_anchor_artwork(monkeypatch):
    from apps.card_designs import cards, org_default
    from apps.card_designs.models import CardDesignAsset
    from apps.organizations.models import Organization, OrganizationMakerspace
    from tests.l3_local.helpers import card_space, issue, manager, member

    anchor = card_space("sf21-anchor")
    sibling = card_space("sf21-sibling")
    org = Organization.objects.create(name="Both spaces", slug="sf21-org")
    for space in (anchor, sibling):
        OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    design, _ = org_default.create(manager(anchor), org)
    artwork = CardDesignAsset.objects.create(makerspace=anchor, asset_id=uuid4(), kind="background",
                                             object_key="anchor-art", content_type="image/png", ready=True)
    document = design.document
    document["front"]["background"] = {"kind": "image", "asset_id": str(artwork.asset_id)}
    design.published_document, design.published_revision = document, design.revision
    design.save(update_fields=["published_document", "published_revision"])
    card = issue(sibling, member(sibling)[1])
    monkeypatch.setattr(cards, "read_optional", lambda key: b"anchor artwork" if key == artwork.object_key else None)
    renderer = Mock(return_value=b"rendered")
    monkeypatch.setattr(cards, "render_png", renderer)
    assert cards.render("member_card", card, fmt="png")[0] == b"rendered"
    context = renderer.call_args.args[1]
    assert context.assets == {str(artwork.asset_id): b"anchor artwork"}
    assert card.makerspace_id == sibling.pk


def test_sf22_card_batch_skips_revoked_after_queueing(monkeypatch):
    from apps.card_designs import job_outputs, job_runner
    from apps.card_designs.models import CardJob
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("sf22-job")
    CardJob.objects.filter(makerspace=w.space).update(state=CardJob.State.SUCCEEDED)  # one bulk job at a time
    job = CardJob.objects.create(makerspace=w.space, requested_by=w.sm, kind="zip", scope="member_cards",
                                 targets=[w.mc.pk], total=1, idempotency_key="sf22")
    w.mc.revoked_at = timezone.now()
    w.mc.save(update_fields=["revoked_at"])
    render = Mock(return_value=(None, "", []))
    monkeypatch.setattr(job_outputs, "render_chunk", render)
    assert job_runner._do_chunk(job, "member_card", job.targets) == (0, 1)
    assert job.params["revoked_skips"] == 1
    assert render.call_args.args[2] == []
    job.params["include_revoked"] = True
    assert job_runner._do_chunk(job, "member_card", job.targets) == (1, 0)
    assert [card.pk for card in render.call_args.args[2]] == [w.mc.pk]


def test_sf23_failed_object_delete_keeps_result_and_failed_part(monkeypatch):
    from apps.card_designs import job_outputs, storage, tasks
    from apps.card_designs.models import CardJob
    from apps.evidence.storage import StorageUnavailable
    from tests.l3_local.helpers import card_space

    space = card_space("sf23-result")
    now = timezone.now()
    job = CardJob.objects.create(makerspace=space, kind="zip", scope="member_cards", state=CardJob.State.SUCCEEDED,
                                 idempotency_key="sf23", finished_at=now - timedelta(days=8),
                                 result_expires_at=now - timedelta(days=1), result_key="result", result_size=20,
                                 parts=["gone", "stuck"])

    def delete(key):
        if key != "gone":
            raise StorageUnavailable()

    monkeypatch.setattr(storage, "delete", delete)
    monkeypatch.setattr(job_outputs, "delete", delete)
    tasks.purge_expired_card_job_results()
    job.refresh_from_db()
    assert (job.result_key, job.result_size, job.parts) == ("result", 20, ["stuck"])


def test_sf26_revoked_cards_refuse_holder_writes_with_concealed_error():
    from tests.card_designs.flow_cd_world import rich_world
    from tests.l3_local.helpers import client

    w = rich_world("sf26-owner")
    w.ec.status = "revoked"
    w.ec.revoked_at = timezone.now()
    w.ec.save(update_fields=["status", "revoked_at"])
    api = client(w.mem)
    for method, name, data in (
        ("patch", "member-card-settings", {"extras_opted_in": True, "blood_group": "O+"}),
        ("post", "member-card-holder-photo", {"content_type": "image/png"}),
        ("post", "member-card-rotate-link", {}),
    ):
        response = getattr(api, method)(reverse(name, args=["event_card", w.ec.pk]), data, format="json")
        assert response_pair(response) == (404, "not_found")


def test_sf27_photo_cleanup_refuses_replaced_source_with_typed_conflict(monkeypatch):
    from apps.card_designs import photo_cleanup
    from apps.card_designs.models import CardJob
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("sf27-cleanup")
    photo = f"card-photos/{w.space.pk}/new"
    w.ec.photo_object_key = photo
    w.ec.save(update_fields=["photo_object_key"])
    job = CardJob.objects.create(makerspace=w.space, scope="event", requested_by=w.mem, kind="photo_cleanup",
                                 state="succeeded", result_key="candidate", idempotency_key="sf27",
                                 targets=[w.ec.pk], params={"source_key": "old"})
    read = Mock()
    monkeypatch.setattr(photo_cleanup, "get_bytes", read)
    with pytest.raises(photo_cleanup.CardPhotoChanged) as exc:
        photo_cleanup.accept(w.mem, "event_card", w.ec, job)
    assert (exc.value.status_code, str(exc.value.detail["code"])) == (409, "card_photo_changed")
    assert not read.called
    w.ec.refresh_from_db()
    assert w.ec.photo_object_key == photo


def test_sf28_stale_pending_font_is_redispatched_once(monkeypatch, django_capture_on_commit_callbacks):
    from apps.card_designs import font_fetch, tasks
    from apps.card_designs.models import CardFont

    row = CardFont.objects.create(family="Example Font", weight=400)
    CardFont.objects.filter(pk=row.pk).update(requested_at=timezone.now() - timedelta(hours=1))
    monkeypatch.setattr(font_fetch, "catalogue", lambda: {"Example Font": {"weights": [400]}})
    dispatch = Mock()
    monkeypatch.setattr(tasks.fetch_card_font_task, "delay", dispatch)
    with django_capture_on_commit_callbacks(execute=True):
        assert font_fetch.request_family("Example Font") == [400]
        assert font_fetch.request_family("Example Font") == []
    dispatch.assert_called_once_with("Example Font")


def test_sf30_publish_withdraws_pending_approval_and_refuses_archived_edits(monkeypatch):
    from apps.card_designs import designs, notifications, resolution
    from apps.card_designs.models import CardDesignApproval
    from tests.l3_local.helpers import card_space, manager

    space = card_space("sf30-design")
    actor = manager(space)
    row, _ = resolution.get_or_create(space, "member_cards", actor=actor)
    pending = CardDesignApproval.objects.create(design=row, revision=row.revision, requested_by=actor)
    monkeypatch.setattr(designs.approval, "needs_approval", lambda *_: False)
    designs.publish(actor, row)
    pending.refresh_from_db()
    assert pending.decision == "withdrawn"
    assert not notifications._eligible_design(SimpleNamespace(
        source_id=pending.pk, makerspace_id=space.pk, event="card_design_pending"))
    assert _audit(space, "card_design.published").count() == 1
    type(row).objects.filter(pk=row.pk).update(archived_at=timezone.now())
    with pytest.raises(designs.DesignConflict) as exc:
        designs.save(actor, row, row.document, expected_revision=row.revision)
    assert (exc.value.status_code, exc.value.detail["detail"].code) == (409, "card_design_conflict")


def test_sf31_event_card_reconcile_is_retryable_after_publish(monkeypatch):
    from apps.card_designs import notifications, resolution
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("sf31-design")
    row, _ = resolution.get_or_create(w.space, "event_card", actor=w.sm, event=w.event)
    type(row).objects.filter(pk=row.pk).update(event_reconcile_due_at=timezone.now())
    run = Mock(side_effect=[RuntimeError("injected"), (1, 0)])
    monkeypatch.setattr("apps.events.id_cards.reconcile_event", run)
    notifications.design_published(row.pk)
    row.refresh_from_db()
    assert row.event_reconcile_due_at > timezone.now()
    assert _audit(w.space, "card_design.event_reconcile_failed").count() == 1
    type(row).objects.filter(pk=row.pk).update(event_reconcile_due_at=timezone.now())
    notifications.design_published(row.pk)
    notifications.design_published(row.pk)
    row.refresh_from_db()
    assert row.event_reconcile_due_at is None
    assert run.call_count == 2


def test_sf35_archive_now_converts_schedule_and_legacy_due_row_recovers():
    from apps.makerspaces.archive_requests import direct_archive
    from apps.space_controls.models import SpaceControlState
    from apps.space_controls.services_schedule import run_archive, schedule
    from tests.r2_superadmin_local.helpers import control, space, superadmin

    root = superadmin("sf35-admin")
    now = timezone.now()
    active = space("sf35-immediate")
    schedule(root, active.pk, archive_on=now + timedelta(days=2), purge_grace_days=10)
    response = control(root, active, "archive")
    assert response_pair(response) == (200, None)
    updated = SpaceControlState.objects.get(makerspace=active)
    active.refresh_from_db()
    assert updated.archive_on is None
    assert updated.purge_due_at == active.archived_at + timedelta(days=10)
    assert run_archive(updated.pk, now + timedelta(days=3)) is False

    legacy = space("sf35-legacy")
    schedule(root, legacy.pk, archive_on=now + timedelta(days=2), purge_grace_days=10)
    legacy = direct_archive(legacy, root)
    updated = SpaceControlState.objects.get(makerspace=legacy)
    assert run_archive(updated.pk, now + timedelta(days=3)) is True
    updated.refresh_from_db()
    assert updated.archive_on is None
    assert updated.purge_due_at == legacy.archived_at + timedelta(days=10)
    assert _audit(legacy, "makerspace.archived").count() == 1


def test_sf36_schedule_failure_defers_poisoned_batch_and_is_visible(monkeypatch):
    from apps.space_controls import health, services_schedule, tasks
    from apps.space_controls.models import SpaceControlState
    from tests.r2_superadmin_local.helpers import space, superadmin

    root = superadmin("sf36-admin")
    now = timezone.now()
    bad, good = space("sf36-bad"), space("sf36-good")
    first = SpaceControlState.objects.create(makerspace=bad, archive_on=now - timedelta(days=2), scheduled_by=root)
    second = SpaceControlState.objects.create(makerspace=good, archive_on=now - timedelta(days=1), scheduled_by=root)
    run = Mock(side_effect=[RuntimeError("bad row"), True])
    monkeypatch.setattr(services_schedule, "run_archive", run)
    monkeypatch.setattr(tasks, "BATCH", 1)
    assert tasks.run_schedules(now)["failed"] == 1
    assert health.card(bad)["schedule"]["last_schedule_error_at"] == now
    assert tasks.run_schedules(now + timedelta(seconds=1))["archived"] == 1
    assert run.call_args_list == [call(first.pk, now), call(second.pk, now + timedelta(seconds=1))]
    assert _audit(bad, "space_control.schedule_failed").count() == 1


def test_sf37_retry_sends_only_failed_announcement_recipients(monkeypatch):
    from apps.space_controls import announcements
    from tests.r2_superadmin_local.helpers import api, space, superadmin

    root = superadmin("sf37-admin")
    tenant = space("sf37-announced")
    url = reverse("admin-platform-announcements")
    api_client = api(root)
    response = api_client.post(url, {"title": "Scheduled maintenance", "body": "Test body", "send_email": True,
                                     "audience": "selected_spaces", "makerspace_ids": [tenant.pk]}, format="json")
    assert response_pair(response) == (201, None)
    pk = response.data["id"]
    monkeypatch.setattr(announcements, "_recipients", lambda *_: {"1": "one@example.test", "2": "two@example.test"})
    dispatch = Mock(side_effect=[SimpleNamespace(status="sent"), RuntimeError("injected"), SimpleNamespace(status="sent")])
    monkeypatch.setattr("apps.integrations.dispatch.dispatch_email", dispatch)
    assert announcements.send_due_emails() == {"announcements": 1}
    retry = api_client.post(reverse("admin-platform-announcement-retry-email", args=[pk]))
    assert response_pair(retry) == (200, None)
    assert retry.data["email_failed_count"] == 1 and retry.data["email_recipient_count"] == 1
    assert announcements.send_due_emails() == {"announcements": 1}
    assert [invocation.kwargs["to_email"] for invocation in dispatch.call_args_list] == [
        "one@example.test", "two@example.test", "two@example.test",
    ]
    assert response_pair(api_client.post(reverse("admin-platform-announcement-retry-email", args=[pk]))) == (
        409, "announcement_email_retry_unavailable",
    )


def test_sf38_announcement_null_start_replays_same_creation():
    from apps.space_controls.models import PlatformAnnouncement
    from tests.r2_superadmin_local.helpers import api, superadmin

    client = api(superadmin("sf38-admin"))
    url = reverse("admin-platform-announcements")
    body = {"title": "Single announcement", "body": "Test body", "starts_at": None}
    first = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="announcement")
    second = client.post(url, body, format="json", HTTP_IDEMPOTENCY_KEY="announcement")
    assert response_pair(first) == response_pair(second) == (201, None)
    assert first.data["id"] == second.data["id"]
    assert PlatformAnnouncement.objects.count() == 1
    changed = client.post(url, {**body, "body": "Different"}, format="json", HTTP_IDEMPOTENCY_KEY="announcement")
    assert response_pair(changed) == (409, "idempotency_key_reused")


def test_sf39_unarchive_audits_previously_scheduled_purge():
    from apps.makerspaces.archive_requests import direct_archive
    from apps.space_controls.models import SpaceControlState
    from apps.space_controls.services_schedule import schedule
    from tests.r2_superadmin_local.helpers import control, space, superadmin

    tenant = space("sf39-unarchive")
    root = superadmin("sf39-admin")
    direct_archive(tenant, root)
    schedule(root, tenant.pk)
    previous = SpaceControlState.objects.get(makerspace=tenant)
    response = control(root, tenant, "unarchive")
    assert response_pair(response) == (200, None)
    assert _audit(tenant, "space_control.schedule_cancelled").get().meta == {
        "reason_code": "space_unarchived", "scheduled_by_id": root.pk, "archive_on": None,
        "purge_due_at": previous.purge_due_at.isoformat(), "scheduled_at": previous.scheduled_at.isoformat(),
    }


def _display_world(slug):
    from tests.l3_local.helpers import card_space, client, manager

    space = card_space(slug, modules=("presence", "machines"),
                       features=("presence.public_display", "display.anthias_push"))
    actor = manager(space)
    return space, actor, client(actor)


def _due_presence(space, label, now):
    from apps.presence.models import PresenceSession
    from tests.l3_local.helpers import member

    account, membership = member(space, label)
    return PresenceSession.objects.create(makerspace=space, account=account, member=account, membership=membership,
                                          started_at=now - timedelta(hours=1), expires_at=now - timedelta(minutes=3))


def test_sf40_presence_expiry_failure_keeps_healthy_row_committed(monkeypatch):
    from apps.presence.models import PresenceSession
    from apps.presence.tasks import sweep_presence

    space, _, _ = _display_world("sf40-presence")
    now = timezone.now()
    bad = _due_presence(space, "first", now)
    ok = _due_presence(space, "second", now)
    real_save = PresenceSession.save

    def save(row, *args, **kwargs):
        if row.pk == bad.pk:
            raise RuntimeError("injected")
        return real_save(row, *args, **kwargs)

    monkeypatch.setattr(PresenceSession, "save", save)
    monkeypatch.setattr("apps.presence.tasks.remind", Mock())
    counts = sweep_presence(now=now)
    assert (counts["expired"], counts["failed"]) == (1, 1)
    bad.refresh_from_db()
    ok.refresh_from_db()
    assert bad.ended_at is None and ok.ended_at == ok.expires_at


def test_sf41_disabled_presence_expires_sessions_without_reminders(monkeypatch):
    from apps.presence.tasks import sweep_presence

    space, _, _ = _display_world("sf41-presence")
    now = timezone.now()
    row = _due_presence(space, "expired", now)
    previous = space.enabled_modules
    space.enabled_modules = [key for key in previous if key != "presence"]
    space.save(update_fields=["enabled_modules"])
    reminder = Mock()
    monkeypatch.setattr("apps.presence.tasks.remind", reminder)
    assert sweep_presence(now=now)["expired"] == 1
    space.enabled_modules = previous
    space.save(update_fields=["enabled_modules"])
    sweep_presence(now=now + timedelta(seconds=5))
    row.refresh_from_db()
    assert row.ended_at == row.expires_at and row.end_reason == "expired"
    reminder.assert_not_called()


def test_sf42_legacy_paired_screen_does_not_abort_sync(monkeypatch, settings):
    from apps.presence import anthias_sync, display_pairing
    from apps.presence.models_anthias import AnthiasAssetLink, AnthiasPlayer
    from apps.presence.models_display import DisplayScreen

    settings.PUBLIC_APP_BASE_URL = "https://spaces.example.test"
    space, actor, client = _display_world("sf42-player")
    player = AnthiasPlayer.objects.create(makerspace=space, name="Player", host_url="http://192.168.1.20")
    code = DisplayScreen.objects.create(makerspace=space, token_digest="digest", code_expires_at=timezone.now())
    linked, _ = display_pairing.provision(actor, space, {"name": "URL screen"})
    code.players.add(player)
    linked.players.add(player)
    remote = Mock()
    remote.detect.return_value = ("v2", "1")
    remote.find.return_value = ""  # nothing of this screen is on the player yet
    remote.create.return_value = "new"
    monkeypatch.setattr(anthias_sync, "AnthiasClient", lambda *_: remote)
    synced = anthias_sync.sync_player(player, actor)
    assert synced.last_error == "no_link"
    assert AnthiasAssetLink.objects.get(player=player).display_id == linked.pk
    assert _audit(space, "presence.anthias_synced").get().meta["skipped_display_ids"] == [code.pk]
    endpoint = reverse("admin-presence-display-players", args=[space.pk, code.pk])
    cleared = client.put(endpoint, {"player_ids": []}, format="json")
    assert response_pair(cleared) == (200, None)
    refused = client.put(endpoint, {"player_ids": [player.pk]}, format="json")
    assert response_pair(refused) == (400, "no_link")


@pytest.mark.parametrize("purge", [False, True], ids=["sf43-remove", "sf63-purge"])
def test_anthias_cleanup_keeps_deleting_after_one_failure(monkeypatch, settings, purge):
    from apps.presence import anthias_sync, display_pairing
    from apps.presence.anthias_client import AnthiasError
    from apps.presence.models_anthias import AnthiasAssetLink, AnthiasPlayer
    from apps.presence.purge import delete

    settings.PUBLIC_APP_BASE_URL = "https://spaces.example.test"
    space, actor, client = _display_world("sf43-cleanup")
    player = AnthiasPlayer.objects.create(makerspace=space, name="Player", host_url="http://192.168.1.20")
    tokens = {}
    for asset in ("first", "second", "third"):
        screen, tokens[asset] = display_pairing.provision(actor, space, {"name": asset})
        AnthiasAssetLink.objects.create(player=player, display=screen, asset_id=asset)
    remote = Mock()
    remote.delete.side_effect = [None, AnthiasError("unreachable"), None]
    monkeypatch.setattr(anthias_sync, "AnthiasClient", lambda *_: remote)
    if purge:
        with connection.cursor() as cursor, transaction.atomic():
            outcome = delete(space, cursor)
        assert outcome["anthias_cleanup_failed"] == 1
        assert _audit(space, "presence.anthias_purge_cleanup_failed").get().meta["cleanup_failed_asset_ids"] == ["second"]
    else:
        response = client.delete(reverse("admin-anthias-player", args=[space.pk, player.pk]))
        assert response_pair(response) == (200, None)
        assert response.data == {"cleanup_failed_count": 1}
        assert _audit(space, "presence.anthias_player_removed").get().meta["cleanup_failed_asset_ids"] == ["second"]
    assert remote.delete.call_args_list == [call("first"), call("second"), call("third")]
    from rest_framework.exceptions import NotFound
    with pytest.raises(NotFound) as exc:
        display_pairing.resolve(tokens["second"])
    assert (exc.value.status_code, exc.value.default_code) == (404, "not_found")


def test_sf44_display_provision_replays_original_id_and_url(settings):
    from apps.presence.models_display import DisplayScreen

    settings.PUBLIC_APP_BASE_URL = "https://spaces.example.test"
    space, _, client = _display_world("sf44-display")
    endpoint = f"/api/v1/admin/makerspace/{space.pk}/presence-displays/link"
    body = {"name": "Front desk"}
    first = client.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="screen")
    again = client.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="screen")
    assert response_pair(first) == response_pair(again) == (201, None)
    assert first.data["id"] == again.data["id"] and first.data["url"] == again.data["url"]
    assert first.data["url"].startswith("https://spaces.example.test/display#k=")
    assert DisplayScreen.objects.filter(makerspace=space).count() == 1
    assert _audit(space, "presence.display_provisioned").count() == 1


def test_sf45_presence_privacy_audits_changed_values():
    from apps.presence import privacy
    from tests.l3_local.helpers import member

    space, actor, _ = _display_world("sf45-privacy")
    account, _ = member(space)
    before = privacy.settings_for(space).show_names
    privacy.update_settings(actor, space, {"show_names": not before})
    privacy.update_preference(account, space, True)
    assert _audit(space, "presence.settings_updated").get().meta == {
        "changes": {"show_names": {"before": before, "after": not before}},
    }
    assert _audit(space, "presence.preference_updated").get().meta == {
        "hide_on_display": {"before": False, "after": True},
    }


def test_sf47_reactivation_quota_checked_at_grant_and_completion(settings):
    from apps.devices.models import Device
    from tests.devices.helpers import active_device, create_device, enroll

    settings.MANAGED_PLANS_ENABLED = False
    space, _, client, device_id, _ = active_device("sf47-enrollment")
    space.resource_limit_overrides = {"devices": 1}
    space.save(update_fields=["resource_limit_overrides"])
    assert response_pair(client.post(reverse("devices:admin-device-revoke", args=[device_id]))) == (200, None)
    grant_url = reverse("devices:admin-device-enrollment-create", args=[device_id])
    grant = client.post(grant_url)
    assert response_pair(grant) == (201, None)
    create_device(client, space, name="Replacement")
    refused = client.post(grant_url)
    assert response_pair(refused) == (409, "devices_quota_reached")
    completed, _, _ = enroll(grant.data)
    assert response_pair(completed) == (409, "devices_quota_reached")
    assert Device.objects.get(pk=device_id).status == "revoked"


@pytest.mark.parametrize("kind", ["generic_snapshot", "watch_snapshot", "shelf"])
def test_replayed_device_writes_consume_one_slot(kind):
    from tests.devices.route_world_cx11b_g3 import world
    from tests.devices.test_cross_audit_creator_capacity_cx9_wp2 import allowance, request

    w = world(False)
    caller, route, args, body = request(w, kind)
    endpoint = reverse("devices:" + route, args=args)
    allowance(w, "shelf_checks_monthly" if kind == "shelf" else "adapter_snapshots", 1)
    first = caller.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="device-operation")
    again = caller.post(endpoint, body, format="json", HTTP_IDEMPOTENCY_KEY="device-operation")
    assert response_pair(first) == response_pair(again) == (201, None)
    assert first.data["id"] == again.data["id"]
    assert _audit(w.space, "devices.shelf_check_saved" if kind == "shelf" else "devices.adapter_command_queued").count() == 1


def test_sf49_adapter_bind_rechecks_retired_machine_under_lock(monkeypatch):
    from rest_framework.exceptions import NotFound
    from apps.devices import services_adapter_admin
    from apps.devices.models import AdapterBinding
    from tests.devices.route_world_cx11b_g3 import world

    w = world(False)
    real_lock = services_adapter_admin.lock_tenant

    def retire(space_id):
        space = real_lock(space_id)
        type(w.machine).objects.filter(pk=w.machine.pk).update(is_active=False)
        return space

    monkeypatch.setattr(services_adapter_admin, "lock_tenant", retire)
    with pytest.raises(NotFound) as exc:
        services_adapter_admin.bind(w.actor, w.device, target_type="machine", machine_id=w.machine.pk)
    assert (exc.value.status_code, exc.value.default_code) == (404, "not_found")
    assert AdapterBinding.objects.filter(device=w.device).count() == 1


def test_sf50_repeat_watch_reuses_slot_and_disabled_binding_refuses():
    from apps.devices.models import AdapterBinding
    from tests.devices.route_world_cx11b_g3 import world
    from tests.devices.test_cross_audit_creator_capacity_cx9_wp2 import allowance, request

    w = world(False)
    caller, route, args, body = request(w, "staff_watch")
    allowance(w, "adapter_watch_streams", 1)
    endpoint = reverse("devices:" + route, args=args)
    first = caller.post(endpoint, body, format="json")
    again = caller.post(endpoint, body, format="json")
    assert response_pair(first) == response_pair(again) == (201, None)
    assert first.data["id"] == again.data["id"]
    assert _audit(w.space, "devices.adapter_watch_started").count() == 1
    AdapterBinding.objects.filter(pk=w.binding.pk).update(enabled=False)
    assert response_pair(caller.post(endpoint, body, format="json")) == (409, "capability_missing")


def test_sf52_repeat_session_notice_does_not_roll_back_outer_write():
    from apps.devices.adapter_notifications import notify_session_ending
    from apps.devices.models import AdapterCommand
    from tests.devices.route_world_cx11b_g3 import command, world

    w = world(False)
    session = SimpleNamespace(pk=72, member_id=None)
    notify_session_ending(w.binding, session, 5)
    with transaction.atomic():
        queued = command(w, name="power", params={"on": False})
        assert notify_session_ending(w.binding, session, 4) is False
    assert AdapterCommand.objects.filter(pk=queued.pk).exists()


def test_sf55_failed_shelf_audit_rolls_back_the_command_and_wake(monkeypatch):
    from apps.devices import services_shelf_pointer as pointer
    from apps.devices.models import AdapterCommand
    from tests.devices.route_world_cx11b_g3 import world

    w = world(False, pointer=True)
    monkeypatch.setattr(pointer.audit, "record", _fail)
    wake = Mock()
    monkeypatch.setattr("apps.devices.services_adapter_webhook.wake", wake)
    with pytest.raises(RuntimeError, match="injected"):
        pointer._queue(w.space, w.binding, {"mode": "clear"}, w.actor, "devices.adapter_shelf_cleared", {})
    assert not AdapterCommand.objects.filter(binding=w.binding).exists()
    wake.assert_not_called()


def test_sf58_global_machine_type_has_separate_defaults_per_space():
    from apps.devices.services_adapter_safety import config_of
    from apps.machines.printer_capabilities import resolve_global_printer_type
    from tests.devices.route_world_cx11b_g3 import world
    from tests.devices.helpers import staff_client
    from tests.parity_0120.adapter_api.adapter_case import adapter_case

    w = world(False)
    kind = resolve_global_printer_type()
    assert kind is not None and kind.makerspace_id is None
    type(w.machine).objects.filter(pk=w.machine.pk).update(machine_type=kind)
    url = reverse("devices:admin-adapter-type-profile", args=[w.space.pk, kind.pk])
    saved = w.client.put(url, {"max_session_minutes": 17}, format="json")
    assert response_pair(saved) == (200, None)
    assert w.client.get(url).data["config"]["max_session_minutes"] == 17
    w.binding.refresh_from_db()
    assert config_of(w.binding)["max_session_minutes"] == 17
    other = adapter_case("sf58-other", caps=("status", "control"))["space"]
    _, other_client = staff_client(other, "sf58-second-manager")
    untouched = other_client.get(reverse("devices:admin-adapter-type-profile", args=[other.pk, kind.pk]))
    assert response_pair(untouched) == (200, None)
    assert untouched.data["config"] == {}


def test_sf59_integration_mutation_locks_tenant_before_integration():
    from apps.devices import services_integration_bindings as integrations
    from apps.devices.models import MachineTypeIntegration
    from apps.machines.printer_capabilities import resolve_global_printer_type
    from tests.devices.route_world_cx11b_g3 import world

    w = world(False)
    row = MachineTypeIntegration.objects.create(makerspace=w.space, machine_type=resolve_global_printer_type(),
                                                 kind="printer_agent", created_by=w.actor)
    with CaptureQueriesContext(connection) as queries:
        integrations.update_integration(w.actor, row.pk, {"enabled": True})
    locks = [entry["sql"].upper() for entry in queries if "FOR UPDATE" in entry["sql"].upper()
             or "FOR NO KEY UPDATE" in entry["sql"].upper()]
    tenant = next(index for index, sql in enumerate(locks) if 'MAKERSPACES_MAKERSPACE' in sql)
    integration = next(index for index, sql in enumerate(locks) if 'DEVICES_MACHINETYPEINTEGRATION' in sql)
    assert tenant < integration


def test_sf64_rolled_back_bypass_audit_can_be_recorded_again():
    from apps.space_controls.superadmin_bypass import Bypass, allows, scope
    from tests.r2_superadmin_local.helpers import space, superadmin

    tenant = space("sf64-bypass")
    actor = superadmin("sf64-admin")
    with scope(Bypass(label="operation", actor=actor, phase="confirmed")):
        with pytest.raises(RuntimeError, match="injected"), transaction.atomic():
            assert allows(tenant.pk, "read_only")
            raise RuntimeError("injected")
        with transaction.atomic():
            assert allows(tenant.pk, "read_only")
            assert allows(tenant.pk, "read_only")
    assert _audit(tenant, "space_control.superadmin_bypass").get().meta == {
        "bypass_space_control": "read_only", "path": "operation",
    }


@pytest.mark.django_db(transaction=True)
def test_sf24_concurrent_card_job_replays_id_instead_of_refusing():
    from apps.card_designs import jobs
    from apps.card_designs.models import CardJob
    from tests.l3_local.helpers import card_space, manager

    space = card_space("sf24-jobs")
    actor = manager(space)
    ready = Barrier(2)

    def enqueue():
        close_old_connections()
        try:
            ready.wait(timeout=10)
            return jobs.enqueue(actor, space, "zip", scope="member_cards", targets=[5], revision=1)[0].pk
        finally:
            close_old_connections()

    with patch("apps.card_designs.tasks.dispatch"), ThreadPoolExecutor(max_workers=2) as pool:
        first, second = [future.result(timeout=20) for future in [pool.submit(enqueue), pool.submit(enqueue)]]
    assert first == second
    assert CardJob.objects.filter(makerspace=space).count() == 1
    assert _audit(space, "card_job.queued").count() == 1


@pytest.mark.django_db(transaction=True)
def test_sf25_card_email_cooldown_is_claimed_with_outbox(monkeypatch):
    from apps.card_designs import email
    from apps.integrations.models import EmailLog
    from tests.l3_local.helpers import card_space, issue, member

    space = card_space("sf25-email")
    actor, membership = member(space)
    card = issue(space, membership)
    ready = Barrier(2)

    def arrival():
        close_old_connections()
        try:
            ready.wait(timeout=10)
            return email.send_card_email("member_card", card, actor=actor, explicit=True)
        finally:
            close_old_connections()

    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", Mock())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [future.result(timeout=20) for future in [pool.submit(arrival), pool.submit(arrival)]]
    assert sorted(results) == [False, True]
    assert EmailLog.objects.filter(makerspace=space, source_kind=email.SOURCE_KIND, source_id=card.pk).count() == 1
    assert _audit(space, "member_card.emailed").count() == 1


def test_sf29_email_job_reports_capped_rows_in_result_audit_and_notice(monkeypatch, django_capture_on_commit_callbacks):
    from apps.card_designs import email, job_runner, notifications
    from apps.card_designs.models import CardJob
    from tests.card_designs.flow_cd_world import rich_world
    from tests.l3_local.helpers import issue, member

    w = rich_world("sf29-email")
    other = issue(w.space, member(w.space, "two")[1], w.sm)
    monkeypatch.setattr(email, "daily_cap", lambda _: 1)
    monkeypatch.setattr("apps.integrations.dispatch_outbox._enqueue", Mock())
    copies = []

    def render_notice(**values):
        copies.append(values["owner_body"]())

    monkeypatch.setattr(notifications, "fanout", render_notice)
    job = CardJob.objects.create(makerspace=w.space, requested_by=w.sm, kind="email", scope="member_cards",
                                 targets=[w.mc.pk, other.pk], total=2, idempotency_key="sf29")
    with django_capture_on_commit_callbacks(execute=True):
        assert job_runner.run_chunk(job.pk) is False
    job.refresh_from_db()
    assert (job.state, job.done, job.failed, job.params["capped"]) == ("succeeded", 1, 1, 1)
    meta = _audit(w.space, "card_job.succeeded").get().meta
    assert (meta["done"], meta["failed"], meta["capped"]) == (1, 1, 1)
    assert "Failed 1, including 1 over the limit" in str(copies[-1])


def test_sf32_broker_failure_after_apply_does_not_escape_and_bad_objects_are_deferred(
        monkeypatch, django_capture_on_commit_callbacks):
    from apps.card_designs import photo_batch, tasks
    from apps.card_designs.models_cutout import CardPhotoBatch, CardPhotoBatchItem
    from tests.l3_local.helpers import card_space, manager

    space = card_space("sf32-photos")
    actor = manager(space)
    now = timezone.now()
    batch = CardPhotoBatch.objects.create(makerspace=space, created_by=actor, kind="member_card",
                                         expires_at=now + timedelta(days=3))
    CardPhotoBatchItem.objects.create(batch=batch, position=0, filename="before.png", file_key="old",
                                     holder_id=1, decision="apply")
    monkeypatch.setattr(tasks.process_photo_batch, "delay", _fail)
    with django_capture_on_commit_callbacks(execute=True):
        assert photo_batch.apply(actor, batch, space).state == "applying"
    expired = [CardPhotoBatch.objects.create(makerspace=space, created_by=actor, kind="member_card",
                    expires_at=now - timedelta(days=offset)) for offset in (2, 1)]
    items = [CardPhotoBatchItem.objects.create(batch=row, position=0, filename="upload.png", file_key=key)
             for row, key in zip(expired, ("fails", "purges"))]
    discard = Mock(side_effect=[False, True])
    monkeypatch.setattr(photo_batch, "discard_file", discard)
    photo_batch.purge_expired_batches(limit=1)
    photo_batch.purge_expired_batches(limit=1)
    assert discard.call_args_list == [call("fails"), call("purges")]
    for item in items:
        item.refresh_from_db()
    assert (items[0].file_key, items[1].file_key) == ("fails", "")


@pytest.mark.django_db(transaction=True)
def test_sf33_concurrent_verify_rotations_leave_only_one_live_token():
    from apps.card_designs import tokens
    from apps.card_designs.models import CardVerifyToken
    from tests.l3_local.helpers import card_space, issue, member

    space = card_space("sf33-rotate")
    card = issue(space, member(space)[1])
    ready = Barrier(2)

    def rotate():
        close_old_connections()
        try:
            ready.wait(timeout=10)
            return tokens.rotate("member_card", card).pk
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        rotated = [future.result(timeout=20) for future in [pool.submit(rotate), pool.submit(rotate)]]
    assert len(set(rotated)) == 2
    assert CardVerifyToken.objects.filter(member_card=card, retired_at__isnull=True).count() == 1


def test_sf34_template_delete_and_candidate_discard_are_audited(monkeypatch):
    from apps.card_designs import photo_cleanup, templates
    from apps.card_designs.models import CardJob
    from tests.card_designs.flow_cd_world import rich_world

    w = rich_world("sf34-audit")
    template_id, name = w.tpl.pk, w.tpl.name
    templates.delete(w.sm, w.space, w.tpl)
    assert _audit(w.space, "card_template.deleted").get().meta == {"template_id": template_id, "name": name}
    job = CardJob.objects.create(makerspace=w.space, requested_by=w.mem, kind="photo_cleanup", scope="member_cards",
                                 state="succeeded", result_key="candidate", idempotency_key="sf34")
    monkeypatch.setattr(photo_cleanup, "delete", Mock())
    photo_cleanup.discard(w.mem, job)
    assert _audit(w.space, "card.photo_cleanup_discarded").get().meta["job_id"] == job.pk


def test_sf46_attendance_stays_committed_if_presence_create_fails(monkeypatch, django_capture_on_commit_callbacks):
    from apps.events.models import Event, EventRegistration
    from apps.events.services_checkin import mark_attended_with_event
    from tests.l3_local.helpers import member

    space, actor, _ = _display_world("sf46-attendance")
    account, _ = member(space)
    now = timezone.now()
    event = Event.objects.create(makerspace=space, title="Live workshop", status="published",
                                 starts_at=now - timedelta(hours=1), ends_at=now + timedelta(hours=1))
    row = EventRegistration.objects.create(event=event, member=account, name="Attendee",
                                           email=account.email, status="registered")
    monkeypatch.setattr("apps.presence.services._create", _fail)
    with django_capture_on_commit_callbacks(execute=True):
        mark_attended_with_event(row, actor=actor, source="qr")
    row.refresh_from_db()
    assert row.status == "attended"
    assert _audit(space, "presence.event_attendance_failed").get().meta["registration_id"] == row.pk


def test_sf51_power_off_failure_cannot_undo_max_session_stop(monkeypatch):
    from apps.devices import services_adapter_safety as safety
    from apps.devices.models import AdapterStatus
    from apps.machines.models import MachineSession
    from tests.devices.route_world_cx11b_g3 import world

    w = world(False)
    w.space.enabled_features = sorted(set(w.space.enabled_features) | {"machines.sessions"})
    w.space.save(update_fields=["enabled_features"])
    w.binding.config = {"max_session_minutes": 1}
    w.binding.save(update_fields=["config"])
    AdapterStatus.objects.create(binding=w.binding, makerspace=w.space, state="running",
                                 received_at=w.now, observed_at=w.now)
    session = MachineSession.objects.create(makerspace=w.space, machine=w.machine, machine_type=w.machine.machine_type,
                                            source="staff", member=w.member, started_at=w.now - timedelta(minutes=10))
    monkeypatch.setattr(safety, "queue_power_off", _fail)
    assert safety.sweep_safety(now=w.now)["session_ended"] == 1
    session.refresh_from_db()
    assert session.ended_at == w.now and session.stop_reason == "max_length"
    assert _audit(w.space, "devices.adapter_safety_failed").get().meta["step"] == "max_session_power_off"


@pytest.mark.django_db(transaction=True)
def test_sf53_staff_can_apply_held_printer_report_after_revoke():
    from rest_framework.exceptions import PermissionDenied
    from apps.devices import services_identity
    from apps.devices.services_printer_apply import approve_report, report_result
    from tests.devices.printer_helpers import printer_case, result_payload

    case = printer_case("sf53-review", leased=True)
    payload = result_payload(case)
    held = report_result(case["principal"], case["job"].pk, payload)
    assert held.state == "needs_review"
    services_identity.revoke_device(case["actor"], held.device_id)
    with pytest.raises(PermissionDenied) as exc:
        report_result(case["principal"], held.pk, payload)
    assert (exc.value.status_code, exc.value.default_code) == (403, "permission_denied")
    assert approve_report(case["actor"], held.pk).state == "applied"
    assert _audit(case["space"], "devices.printer_result_applied").get().actor_id == case["actor"].pk


def test_sf56_expired_webhooks_are_pruned_for_revoked_device(monkeypatch):
    from apps.devices import services_adapter_webhook as webhook
    from apps.devices.models import AdapterWebhookDelivery
    from tests.devices.route_world_cx11b_g3 import world

    w = world(False)
    w.device.status = "revoked"
    w.device.save(update_fields=["status"])
    old, fresh = [AdapterWebhookDelivery.objects.create(
        makerspace=w.space, device=w.device, event_type="command.queued", created_at=at)
        for at in (w.now - timedelta(days=webhook.RETENTION_DAYS + 1), w.now)]
    dispatch = Mock()
    monkeypatch.setattr(webhook, "deliver", dispatch)
    assert webhook.sweep(now=w.now)["pruned"] == 1
    assert not AdapterWebhookDelivery.objects.filter(pk=old.pk).exists()
    assert AdapterWebhookDelivery.objects.filter(pk=fresh.pk, status="pending").exists()
    dispatch.assert_not_called()


def test_sf15_series_replay_leaves_one_included_hours_debit_per_booking():
    from apps.bookings.models_included_hours import IncludedHoursUsage
    from apps.bookings.services_recurrence import create_recurring_bookings
    from apps.hardware_requests.submission_idempotency import SubmissionKey
    from tests.bookings.test_included_hours_221d import slot, world

    space, staff, member, room, term, _ = world("sf15-hours", hours=12, approval="approve")
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.recurring"})
    space.save(update_fields=["enabled_features"])
    start, end = slot(hours=1)
    values = {"starts_at": start, "ends_at": end, "count": 2}
    submission = SubmissionKey.parse("sf15-series-hours", actor=staff, operation="booking.recurrence", payload=values)
    first = create_recurring_bookings(room, actor=staff, member=member, submission=submission, **values)
    replay = create_recurring_bookings(room, actor=staff, member=member, submission=submission, **values)
    assert first == replay
    assert [row["status"] for row in replay] == ["pending", "pending"]
    usage = IncludedHoursUsage.objects.filter(term=term, entry="consume")
    assert sorted(usage.values_list("booking_id", "minutes")) == sorted((row["booking_id"], 60) for row in replay)


def test_sf48_camera_command_refuses_binding_disabled_during_enqueue(monkeypatch):
    from apps.devices import services_adapter_commands
    from apps.devices.models import AdapterBinding
    from tests.devices.route_world_cx11b_g3 import world
    from tests.devices.test_cross_audit_creator_capacity_cx9_wp2 import request

    w = world(False)
    caller, route, args, body = request(w, "generic_snapshot")
    real_lock = services_adapter_commands.lock_tenant

    def disable(space_id):
        space = real_lock(space_id)
        AdapterBinding.objects.filter(pk=w.binding.pk).update(enabled=False)
        return space

    monkeypatch.setattr(services_adapter_commands, "lock_tenant", disable)
    result = caller.post(reverse("devices:" + route, args=args), body, format="json", HTTP_IDEMPOTENCY_KEY="late-disable")
    assert response_pair(result) == (409, "capability_missing")
    assert not _audit(w.space, "devices.adapter_command_queued").exists()


def test_sf37_expired_announcement_records_skip_without_attempt(monkeypatch):
    from apps.space_controls import announcements
    from apps.space_controls.models import PlatformAnnouncement
    from tests.r2_superadmin_local.helpers import superadmin

    actor = superadmin("sf37-expired")
    now = timezone.now()
    row = PlatformAnnouncement.objects.create(title="Ended", body="Nothing to send", created_by=actor,
                                                send_email=True, starts_at=now - timedelta(days=2),
                                                ends_at=now - timedelta(days=1))
    dispatch = Mock()
    monkeypatch.setattr(announcements, "_deliver", dispatch)
    assert announcements.send_due_emails(now) == {"announcements": 0}
    row.refresh_from_db()
    assert row.email_skipped_at == now and row.email_sent_at is None
    dispatch.assert_not_called()
    assert AuditLog.objects.filter(action="space_control.announcement_email_skipped", target_id=str(row.pk)).count() == 1
