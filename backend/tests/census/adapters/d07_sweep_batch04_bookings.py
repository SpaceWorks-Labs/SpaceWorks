"""Owned booking, campaign and website subjects for the D07 role control."""
from contextlib import contextmanager
from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock, patch
from uuid import uuid4


ARRIVAL = frozenset({"admin-booking-arrival-resolve", "admin-booking-arrival-reverse", "admin-booking-pass"})
ENDED = frozenset({"admin-booking-complete", "admin-booking-no-show"})
BOOKINGS = ARRIVAL | ENDED | {"admin-booking-reject", "admin-booking-restore", "admin-booking-time-edit"}
BROADCASTS = frozenset({"admin-booking-broadcast-queue", "admin-booking-broadcasts"})
WEBSITE_MEDIA = frozenset({("admin-booking-website-asset", "GET"), ("admin-booking-website-assets", "POST")})
WEBSITE = WEBSITE_MEDIA | {("admin-booking-website", "PUT"), ("admin-booking-website-release", "POST")}
CASES = WEBSITE | {(name, "POST") for name in BOOKINGS | BROADCASTS}


def new_room(world, *, public=False, approval_mode="instant"):
    from apps.bookings import services

    return services.create_space(makerspace=world.space, actor=world.actor, name=f"D07 room {uuid4().hex[:8]}",
        kind="other", description="", capacity=8, location="", is_public=public, approval_mode=approval_mode)


def new_house_booking(world, room, starts):
    from apps.bookings import services

    return services.create_booking(room, starts_at=starts, ends_at=starts + timedelta(hours=1),
                                   house=True, actor=world.actor)


def booking_command(world, name):
    # 1290 sweep: seed the exact scanner and reservation states through booking writers; backend/apps/bookings/services_arrival.py:28-75, services_transitions.py:36-37, services_bookings.py:250-261 and services_restore.py:44-58
    from django.utils import timezone
    from apps.bookings import services
    from apps.bookings.services_arrival import confirm_arrival, qr_value
    from apps.bookings.services_transitions import cancel_booking
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.rbac_f6_helpers import community_member

    with boundary_tenant_write(world.space.pk):
        room = new_room(world, approval_mode="approve" if name == "admin-booking-reject" else "instant")
        now = timezone.now()
        starts = now + timedelta(days=2)
        if name in ARRIVAL:
            room = services.update_booking_rules(room, actor=world.actor, booking_lead_time_minutes=0)
            booking = new_house_booking(world, room, now + timedelta(minutes=10))
            credential = qr_value(booking)
            if name.endswith("resolve"):
                return {"pk": room.pk}, {"credential": credential}, booking
            booking = confirm_arrival(room, credential, actor=world.actor)
            return {"pk": room.pk, "booking_id": booking.pk}, None, booking
        if name == "admin-booking-reject":
            booking = services.create_booking(room, starts_at=starts, ends_at=starts + timedelta(hours=1),
                name="D07 booker", email="d07-booker@example.test", phone="+14155552671")
            return {"pk": booking.pk}, {"reason": "D07 census decision"}, booking
        if name in {"admin-booking-restore", "admin-booking-time-edit"}:
            # 1290 sweep: restoring and rescheduling require a live booking owner; backend/apps/bookings/services_restore.py:39-58 and services_staff_edit.py:49-61
            member = community_member(world.space, f"d07-room-owner-{uuid4().hex[:8]}").user
            booking = services.create_booking(room, starts_at=starts, ends_at=starts + timedelta(hours=1),
                                               member=member, actor=world.actor)
            if name == "admin-booking-restore":
                booking = cancel_booking(booking, actor=world.actor)
                return {"pk": booking.pk}, None, booking
            moved = starts + timedelta(days=1)
            return {"pk": booking.pk}, {"starts_at": moved.isoformat(),
                                          "ends_at": (moved + timedelta(hours=1)).isoformat()}, booking
        if name in ENDED:
            # Create the reservation as it would have been made, then dispatch on the live clock.
            with patch("apps.bookings.services_bookings.timezone.now", return_value=now - timedelta(days=2)):
                booking = new_house_booking(world, room, now - timedelta(hours=2))
            return {"pk": booking.pk}, None, booking
    raise AssertionError(f"Unknown D07 booking control {name}")


def broadcast_command(world, name):
    # 1290 sweep: compose with a live future window and queue a real draft; backend/apps/bookings/services_broadcasts.py:31-68
    from django.utils import timezone
    from apps.bookings.services_broadcasts import compose
    from apps.tenant_migration.gate_runtime import boundary_tenant_write

    start = timezone.now() + timedelta(days=1)
    facts = {"subject": "D07 booking notice", "body": "Workshop arrangements", "statuses": ["confirmed"],
             "window_start": start, "window_end": start + timedelta(days=1)}
    with boundary_tenant_write(world.space.pk):
        room = new_room(world)
        if name.endswith("queue"):
            campaign = compose(room, world.actor, **facts)
            return {"pk": room.pk, "campaign_id": campaign.pk}, None, campaign
    for field in ("window_start", "window_end"):
        facts[field] = facts[field].isoformat()
    return {"pk": room.pk}, facts, None


@contextmanager
def website_storage():
    # 1290 sweep: keep conversion, key ownership and upload cleanup live using local private bytes; backend/apps/makerspaces/website_assets.py:95-115 and website_serving.py:34-49
    from botocore.exceptions import ClientError
    from apps.evidence import storage
    from apps.makerspaces import website_assets

    objects = {}

    def put(*, Bucket, Key, Body, ContentType):
        assert Bucket and ContentType in {"application/octet-stream", "image/webp"}
        objects[Key] = Body

    def head(*, Bucket, Key):
        if Key not in objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "HeadObject")
        return {"ContentLength": len(objects[Key])}

    def get(*, Bucket, Key):
        head(Bucket=Bucket, Key=Key)
        return {"Body": BytesIO(objects[Key])}

    def delete(key):
        objects.pop(key, None)
        return True

    client = Mock(put_object=Mock(side_effect=put), head_object=Mock(side_effect=head),
                  get_object=Mock(side_effect=get))
    with patch.object(storage, "_client", return_value=client), patch.object(website_assets, "delete_object", delete):
        yield objects


def website_command(world, case, objects):
    # 1290 sweep: save/release against the room's real revision and serve an owned uploaded image; backend/apps/bookings/services_website.py:36-74 and services_website_assets.py:16-35,48-51
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.bookings.services_website import own_page, save_content
    from apps.bookings.services_website_assets import upload_asset
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_state_builders import png_bytes

    name, method = case
    with boundary_tenant_write(world.space.pk):
        room = new_room(world, public=name.endswith("release"))
        if case not in WEBSITE_MEDIA:
            content = {"revision": 0, "sections": [{"kind": "rules", "slug": "room-rules", "title": "Room rules",
                                                     "body": "Return your tools.", "visibility": "published"}]}
            if method == "PUT":
                return {"pk": room.pk}, content, None
            save_content(room, actor=world.actor, data=content)
            return {"pk": room.pk}, {"revision": own_page(room).revision, "released": True}, None
    file = SimpleUploadedFile("room.png", png_bytes(), "image/png")
    if method == "POST":
        return {"pk": room.pk}, {"file": file, "alt_text": "D07 room image"}, None
    asset = upload_asset(room, actor=world.actor, file=file, alt_text="D07 retained room image")
    return {"pk": room.pk, "asset_id": asset.pk}, None, objects[asset.object_key]


def assert_control(op, prepared, response, witness):
    # 1290 sweep: verify the specific reservation, campaign, revision or image before the role probes; backend/apps/bookings/views_arrival.py:44-48,64-73, views_broadcasts.py:50-68 and views_website_admin.py:68-109
    name, data = op.bare_name, getattr(response, "data", None)
    if name in ARRIVAL:
        if name.endswith("resolve"):
            assert (data["booking_id"], data["can_arrive"]) == (witness.pk, True)
        elif name.endswith("reverse"):
            assert (data["booking_id"], data["arrived_at"]) == (witness.pk, None)
        else:
            assert response.content.startswith(b"%PDF-")
    if name in ENDED | {"admin-booking-reject", "admin-booking-restore"}:
        statuses = {"complete": "completed", "no-show": "no_show", "reject": "rejected", "restore": "confirmed"}
        assert (data["id"], data["status"]) == (witness.pk, statuses[name.removeprefix("admin-booking-")])
    if name == "admin-booking-time-edit":
        from django.utils.dateparse import parse_datetime

        assert data["id"] == witness.pk
        assert all(parse_datetime(data[field]) == parse_datetime(prepared.body[field]) for field in ("starts_at", "ends_at"))
    if name in BROADCASTS and op.method == "POST":
        assert data["status"] == ("queued" if witness else "draft")
        if witness:
            assert data["id"] == witness.pk
    if (name, op.method) in WEBSITE:
        if name == "admin-booking-website-asset":
            assert response.content == witness
            assert response["Cache-Control"] == "private, no-store"
        elif name.endswith("assets"):
            assert data["alt_text"] == prepared.body["alt_text"] and data["size_bytes"] > 0
        else:
            from apps.bookings.models_website import BookingResourcePage

            # 1273 lane 5: the first save of a room with no page row creates it at the model's default revision, then bumps it once
            first = BookingResourcePage._meta.get_field("revision").default
            sent = prepared.body["revision"]
            assert data["revision"] == (sent + 1 if sent else first + 1)
            assert [section["slug"] for section in data["sections"]] == ["room-rules"]
            assert data["released"] is (name.endswith("release"))
