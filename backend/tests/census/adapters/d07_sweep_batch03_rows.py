"""Live subjects for batch 03, with the SDK boundary local to each media case."""
from contextlib import contextmanager
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4


MEDIA_ROUTES = frozenset({
    "admin-bookable-space-image-delete", "admin-bookable-space-image-finalize",
    "admin-bookable-space-photo-order", "admin-bookable-space-photos",
})
BOOKING_ROUTES = frozenset({
    "admin-bookable-space-deactivate", "admin-bookable-space-reactivate",
    "admin-booking-approve", "admin-booking-arrival-confirm",
    "admin-booking-arrival-depart",
})
SPONSOR_RESUME = "events-programme-admin-sponsor-resume-download"
FIXTURE_ROUTES = BOOKING_ROUTES | MEDIA_ROUTES | {
    SPONSOR_RESUME, "admin-event-broadcast-cancel", "admin-api-clients", "admin-asset-warranty",
    "admin-machine-type-policy", "admin-machine-type-job-settings",
}


@contextmanager
def booking_storage():
    # 1290 sweep: keep PNG validation and immutable promotion live with a local SDK; backend/apps/bookings/storage.py:113-130,192-198 and backend/apps/inventory/public_image_promotion.py:42-78
    from botocore.exceptions import ClientError
    from apps.bookings import storage

    objects = {}

    def get(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(objects[Key]), "ContentType": "image/png"}

    def head(*, Bucket, Key):
        return {"ContentLength": len(get(Bucket=Bucket, Key=Key)["Body"].getvalue())}

    def put(*, Bucket, Key, Body, ContentType, IfNoneMatch):
        assert (ContentType, IfNoneMatch) == ("image/png", "*")
        if Key in objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        objects[Key] = Body

    def delete(_client, *, bucket, key):
        objects.pop(key, None)

    def list_versions(*, Bucket, Prefix, MaxKeys):
        return {"Versions": [{"Key": key, "VersionId": "null", "Size": len(data)}
                             for key, data in objects.items() if key.startswith(Prefix)]}

    def delete_versions(*, Bucket, Delete):
        for row in Delete["Objects"]:
            assert row["VersionId"] == "null"
            objects.pop(row["Key"])
        return {}

    client = Mock(get_object=Mock(side_effect=get), head_object=Mock(side_effect=head),
                  put_object=Mock(side_effect=put), list_object_versions=Mock(side_effect=list_versions),
                  delete_objects=Mock(side_effect=delete_versions))
    with patch.multiple(storage, _client=lambda: client, delete_all_versions=delete):
        yield objects


def new_room(world, *, approval_mode="instant"):
    from apps.bookings import services

    return services.create_space(makerspace=world.space, actor=world.actor, name=f"D07 room {uuid4().hex[:8]}",
        kind="other", description="", capacity=8, location="", is_public=False, approval_mode=approval_mode)


def booking_command(world, name):
    # 1290 sweep: use an empty room, an approval-pending booking, or a confirmed booking within scanner time; backend/apps/bookings/services_spaces.py:228-243, admission.py:11-13, services_arrival.py:46-62 and services_departure.py:38-42
    from django.utils import timezone
    from apps.bookings import services
    from apps.bookings.models_departure import DepartureOutcome
    from apps.bookings.services_arrival import qr_value
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    with boundary_tenant_write(world.space.pk):
        pending = name == "admin-booking-approve"
        room = new_room(world, approval_mode="approve" if pending else "instant")
        if name == "admin-bookable-space-reactivate":
            room = services.deactivate_space(room, actor=world.actor)
        if name in {"admin-bookable-space-deactivate", "admin-bookable-space-reactivate"}:
            return {"pk": room.pk}, None
        if pending:
            starts = timezone.now() + timedelta(days=1)
            booking = services.create_booking(room, starts_at=starts, ends_at=starts + timedelta(hours=1),
                name="D07 booker", email="d07-booker@example.test", phone="+14155552671")
            return {"pk": booking.pk}, None
        room = services.update_booking_rules(room, actor=world.actor, booking_lead_time_minutes=0)
        starts = timezone.now() + timedelta(minutes=10)
        booking = services.create_booking(room, starts_at=starts, ends_at=starts + timedelta(hours=1),
                                          house=True, actor=world.actor)
        if name == "admin-booking-arrival-confirm":
            return {"pk": room.pk}, {"credential": qr_value(booking)}
        return {"pk": room.pk, "booking_id": booking.pk}, {"outcome": DepartureOutcome.ALL_GOOD}


def media_command(world, name, objects):
    # 1290 sweep: attach the existing image or photos with the ordinary writers, and stage new bytes under the owned key; backend/apps/bookings/views_admin_space_detail.py:215-268 and backend/apps/bookings/services_gallery.py:58-99
    from apps.bookings import services, services_gallery, storage
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_state_builders import png_bytes

    data = png_bytes()
    with boundary_tenant_write(world.space.pk):
        room = new_room(world)
        key = storage.build_object_key(world.space.pk, room.pk, ".png")
        bindings = {"pk": room.pk}
        if name == "admin-bookable-space-image-delete":
            objects[key] = data
            services.set_space_image(room, actor=world.actor, object_key=key, size_bytes=len(data))
            return bindings, None
        if name == "admin-bookable-space-photo-order":
            ordered = []
            for object_key in (key, storage.build_object_key(world.space.pk, room.pk, ".png")):
                objects[object_key] = data
                photo = services_gallery.attach_photo(room, actor=world.actor, object_key=object_key, size_bytes=len(data))
                ordered.insert(0, photo.pk)
            return bindings, {"order": ordered}
        objects[storage.staging_key(key)] = data
        return bindings, {"object_key": key}


def administrative_rows(op, world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row

    case = (op.bare_name, op.method)
    if case == ("admin-api-clients", "GET"):
        # 1290 sweep: issue a real local server credential for the nonempty page; backend/apps/admin_api/api_client_views.py:85-95,103-117
        from apps.apiclients.models import ApiClient

        with boundary_tenant_write(world.space.pk):
            ApiClient.issue(label="D07 listed client", makerspace=world.space, created_by=world.actor,
                            client_type="server", scopes=["public:read"],
                            allowed_origins=["https://d07-client.example"])  # 1273 lane 5: a client needs one exact origin (origin_validation)
    if case == ("admin-asset-warranty", "GET"):
        # 1290 sweep: give the addressed asset a warranty through upsert; backend/apps/warranty/views.py:37-44 and backend/apps/warranty/services.py:80-105
        from apps.inventory.models import InventoryAsset
        from apps.warranty.services import upsert_warranty

        asset = local_row(InventoryAsset, world)
        with boundary_tenant_write(world.space.pk):
            upsert_warranty(world.actor, asset=asset, data={"vendor_name": "D07 warranty vendor"})
        return {"pk": asset.pk}
    if op.bare_name == "admin-machine-type-policy":
        # 1290 sweep: the fallback has three null overrides, so seed a meaningful reminder; backend/apps/admin_api/views_machine_type_policy.py:47-65
        from apps.machines.models import MachineType
        from apps.machines.policy_settings import update_policy

        kind = local_row(MachineType, world)
        if op.method == "GET":
            with boundary_tenant_write(world.space.pk):
                update_policy(world.actor, world.space, kind, {"cert_reminder_days": 14})
        return {"machine_type_id": kind.pk}
    if op.bare_name == "admin-machine-type-job-settings":
        # 1290 sweep: use the local type assigned to the Machine Manager fixture; backend/apps/admin_api/views_machine_job_board.py:124-133
        from apps.machines.models import MachineType

        return {"type_id": local_row(MachineType, world).pk}
    return {}


def broadcast_cancel(world):
    # 1290 sweep: queue a v1 campaign through its writer so the cancelling actor's role is tested on shared staff history; backend/apps/events/services_broadcasts.py:82-127 and backend/apps/events/programme/broadcast_draft.py:25-35
    from apps.events.services_broadcasts import change, compose

    event = world.objects["event"]
    draft = compose(event, world.actor, subject="D07 notice", body="A census notice", statuses=["registered"],
                    attendance="any", render_schema_version=1)
    campaign = change(draft, world.actor, "queue")
    world.objects["d07_cancel_campaign"] = campaign
    return {"pk": event.pk, "campaign_id": campaign.pk}


@contextmanager
def sponsor_storage():
    # 1290 sweep: supply bytes by the authorized immutable locator, leaving live checks in front of each read; backend/apps/events/judging/provider_runtime.py:46-74 and backend/apps/events/submissions/downloads.py:12-41
    from dataclasses import replace
    from apps.events.submissions import api_runtime

    objects = {}

    def read(locator, *, start, length, timeout_seconds):
        return objects[locator.key][start:start + length]

    with patch.object(api_runtime, "_runtime", replace(api_runtime.runtime(), storage_reader=read)):
        yield objects


def sponsor_resume(world, objects):
    # 1290 sweep: seed the current snapshot, exact sponsor's role source and retained owner-consented PDF; backend/apps/events/judging/sponsors.py:10-26,65-88 and backend/apps/events/judging/sponsor_consent_workflow.py:157-182
    from django.utils import timezone
    from apps.events.judging.definitions_workflow import save_definition
    from apps.events.models import Event, HackathonTrack
    from apps.events.services_event_details import create_event
    from apps.events.services_lifecycle import publish
    from apps.makerspaces.models import MakerspaceMembership
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d02_judging_world import judging
    from tests.census.adapters.d02_workflow_worlds import envelope
    from tests.census.adapters.d07_workflow_rows import programme_rows
    from tests.events.test_sponsor_routes_cx11a_a2 import sponsor_world

    starts = timezone.now() + timedelta(days=1)
    with boundary_tenant_write(world.space.pk):
        draft = create_event(makerspace=world.space, actor=world.actor, title="D07 sponsor resume", description="",
                             starts_at=starts, ends_at=starts + timedelta(hours=1), location="Workshop",
                             capacity=8, is_public=True, registration_audience=Event.RegistrationAudience.ACCOUNTS)
        event = publish(draft, actor=world.actor, publish_without_room=True)
        world.objects.update({"event": event, Event._meta.label: event})
        programme_rows(world)
        judging(world, finalized=False, published=False, round_state="draft")
        track = HackathonTrack.objects.get(pk=save_definition(
            event.pk, actor=world.actor, kind="tracks", data=envelope(name="D07 sponsor track"))["id"])
        # 1273 lane 5: judging() already links its prize and track to the snapshot, and sponsor_world links a prize again
        # (snapshot_prize_unique). Submission snapshot links are trigger-immutable, so never delete them: give the sponsor a
        # prize of its own instead.
        from apps.events.judging.models_definitions import HackathonPrize
        sponsor_prize = HackathonPrize.objects.get(pk=save_definition(
            event.pk, actor=world.actor, kind="prizes", data=envelope(name="D07 sponsor prize", kind="cash",
                                                                   amount_per_winner="5.00"))["id"])
        membership = MakerspaceMembership.objects.get(makerspace=world.space, user=world.actor)
        sponsor, asset, _consent, content = sponsor_world({
            "event": event, "space": world.space, "role": SimpleNamespace(member=world.actor),
            "membership": membership, "track": track, "prize": sponsor_prize,
            "snapshot": world.objects["snapshot"],
        })
        objects[asset.object_key] = content
    return {"pk": event.pk, "sponsor_id": sponsor.pk, "participant_asset_id": asset.pk}, content


def assert_control(op, prepared, response, witness):
    # 1290 sweep: prove the seeded row or mutation in addition to the schema witness; backend/apps/bookings/views_arrival.py:50-57, views_queue.py:141-149, views_gallery.py:116-127 and backend/apps/events/views_broadcasts.py:79-92
    name = op.bare_name
    if name == SPONSOR_RESUME:
        assert response["Content-Length"] == str(len(witness))
        assert response["Cache-Control"] == "private, no-store"
    if (name, op.method) == ("admin-area-overview", "GET"):
        assert response.data["view"] == "finance"
    if name == "admin-event-broadcast-cancel":
        assert (response.data["id"], response.data["status"]) == (prepared.bindings["campaign_id"], "cancelled")
    if name == "admin-bookable-space-reactivate":
        assert (response.data["id"], response.data["is_active"]) == (prepared.bindings["pk"], True)
    if name == "admin-booking-approve":
        assert (response.data["id"], response.data["status"]) == (prepared.bindings["pk"], "confirmed")
    if name == "admin-booking-arrival-confirm":
        assert response.data["arrived_at"] is not None
    if name == "admin-booking-arrival-depart":
        assert response.data["booking_id"] == prepared.bindings["booking_id"]
        assert response.data["departed_at"] is not None
    if name == "admin-bookable-space-photo-order":
        assert [photo["id"] for photo in response.data["results"]] == prepared.body["order"]


COMMAND_FACTS = {
    # 1290 sweep: exercise a change so settings authority runs on the timing field; backend/apps/hardware_requests/loan_depth_views.py:204-211
    ("admin-loan-reservation-policy", "PUT"): {"pickup_window_hours": 24},
    # 1290 sweep: put a concrete value in the nullable reminder projection; backend/apps/admin_api/views_machine_type_policy.py:56-65
    ("admin-machine-type-policy", "PUT"): {"cert_reminder_days": 21},
    # 1290 sweep: exercise the settings delegation gate on a changed intake switch; backend/apps/admin_api/views_machine_job_board.py:25-30,147-160
    ("admin-machine-type-job-settings", "PUT"): {"accepts_job_requests": False},
    # 1290 sweep: supply the name and host required after serializer validation; backend/apps/presence/views_anthias.py:104-125
    ("admin-anthias-players", "POST"): {"name": "D07 player", "host_url": "https://player.example.test"},
    # 1290 sweep: turn on the blind default without changing stocktake access; backend/apps/operations/views_stocktake_discipline.py:94-103
    ("stocktake-policy", "PUT"): {"blind_default": True},
    # 1290 sweep: update a join follow-up value without altering minors clearance; backend/apps/admin_api/views_community_minors.py:88-94
    ("admin-community-policy", "PATCH"): {"join_followup_delay_hours": 72},
    # 1290 sweep: exercise a valid visit reminder setting; backend/apps/admin_api/views_guest_pass_settings.py:56-67
    ("admin-guest-pass-policy", "PATCH"): {"visits_before_join_prompt": 3},
    # Publishing, not the dry run that only counts (admin_api/views_community_minors.py GuardianTermsView).
    ("admin-guardian-terms", "POST"): {"body": "D07 guardian consent", "version": "d07-terms", "dry_run": False},
    # 1290 sweep: use actual layout values from each normalizer; backend/apps/makerspaces/member_card_templates.py:16-30 and backend/apps/bookings/pass_templates.py:10-25
    ("admin-member-card-template", "PUT"): {"orientation": "landscape"},
    ("admin-booking-pass-template", "PUT"): {"paper_size": "LETTER"},
}
