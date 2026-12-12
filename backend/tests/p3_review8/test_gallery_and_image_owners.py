"""Real HTTP attachment charges the immutable promoted bytes in both modes."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.bookings import storage
from apps.bookings.models import BookableSpacePhoto
from apps.events.models import Event, EventSeries
from apps.inventory import public_image_storage
from apps.makerspaces.models import AccountProject, MakerspaceMembership
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.makerspaces.profile_services import profile_for
from .conftest import png
from .test_image_promotion import signed_image_store  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("raced", [False, True])
def test_gallery_stages_promotes_charges_and_refuses_replay(world, signed_image_store, raced):
    client, space = world.client(world.staff), world.resource
    staged_payload = png() + b"original staged size" if raced else png()
    presign = client.post(reverse("admin-bookable-space-photo-presign", kwargs={"pk": space.pk}),
                          {"filename": "room.png", "content_type": "image/png", "size": len(staged_payload)},
                          format="json")
    assert presign.status_code == 201, presign.data
    key = presign.data["object_key"]
    staged = storage.staging_key(key)
    assert [call["Key"] for call in signed_image_store.signed] == [staged]
    reservation = StorageQuotaReservation.objects.get(makerspace=world.space, object_key=key)
    assert (reservation.staging_key, reservation.size_bytes, reservation.converted) == (staged, len(staged_payload), False)
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == 0
    payload = staged_payload
    signed_image_store.objects[staged] = (staged_payload, "image/png")
    if raced:
        payload = png("blue")
        signed_image_store.before_put = lambda final: signed_image_store.objects.update({final: (payload, "image/png")})
    url = reverse("admin-bookable-space-photos", kwargs={"pk": space.pk})
    response = client.post(url, {"object_key": key}, format="json")
    assert response.status_code == 201, response.data
    photo = BookableSpacePhoto.objects.get(space=space)
    assert photo.size_bytes == len(payload)
    reservation.refresh_from_db()
    assert reservation.converted is True
    assert staged not in signed_image_store.objects
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == len(payload)
    signed_image_store.objects[staged] = (png("blue") + b"larger", "image/png")
    replay = client.post(url, {"object_key": key}, format="json")
    assert (replay.status_code, replay.data) == (400, {"object_key": "This image is already in use."})
    assert replay.data["object_key"].code == "invalid"
    assert storage.finalize_upload(key).size == len(payload)
    assert signed_image_store.objects[key] == (payload, "image/png")
    assert signed_image_store.writes == ([] if raced else [key])
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == len(payload)
    assert BookableSpacePhoto.objects.filter(space=space).count() == 1


@pytest.mark.parametrize("target", ["avatar", "project", "event", "series"])
def test_shared_image_owners_charge_once_and_keep_original_on_replay(world, signed_image_store, target):
    if target in {"event", "series"}:
        now = timezone.now() + timedelta(days=2)
        if target == "event":
            holder = Event.objects.create(makerspace=world.space, title="Workshop", starts_at=now,
                                          ends_at=now + timedelta(hours=1), created_by=world.staff)
        else:
            holder = EventSeries.objects.create(makerspace=world.space, title="Weekly", recurrence_timezone="UTC",
                dtstart_local_date=now.date(), dtstart_local_time=now.time().replace(tzinfo=None),
                recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60, created_by=world.staff)
        route = "admin-event-image" if target == "event" else "admin-event-series-image"
        url = reverse(route, kwargs={"pk": holder.pk})
        client, field = world.client(world.staff), "image_key"
        extra = {}
    else:
        membership = MakerspaceMembership.objects.get(makerspace=world.space, user=world.owner)
        profile = profile_for(membership)
        holder = profile if target == "avatar" else AccountProject.objects.create(profile=profile, title="Robot")
        url = reverse("member-profile-image", kwargs={"makerspace_id": world.space.pk})
        client, field = world.client(world.owner), "avatar_key" if target == "avatar" else "image_key"
        extra = {"project_id": holder.pk} if target == "project" else {}
    payload = png()
    presign = client.post(url, {"filename": "picture.png", "content_type": "image/png",
                               "size": len(payload), **extra}, format="json")
    assert presign.status_code == 201, presign.data
    key = presign.data["object_key"]
    staged = public_image_storage.staging_key(key)
    assert [call["Key"] for call in signed_image_store.signed] == [staged]
    reservation = StorageQuotaReservation.objects.get(makerspace=world.space, object_key=key)
    assert (reservation.staging_key, reservation.size_bytes, reservation.converted) == (staged, len(payload), False)
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == 0
    signed_image_store.objects[staged] = (payload, "image/png")
    response = client.put(url, {"object_key": key, **extra}, format="json")
    assert response.status_code == 200, response.data
    holder.refresh_from_db()
    cover = target in {"event", "series"}
    attached = getattr(holder, field)
    assert attached == (key.removesuffix(".png") + ".webp" if cover else key)
    original = signed_image_store.objects[attached]
    if cover:
        assert original[1] == "image/webp" and key not in signed_image_store.objects
    else:
        assert original == (payload, "image/png")
    assert staged not in signed_image_store.objects
    reservation.refresh_from_db()
    assert (reservation.final_key, reservation.converted) == (attached, True)
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == len(original[0])

    signed_image_store.objects[staged] = (b"invalid replay", "image/png")
    replay = client.put(url, {"object_key": key, **extra}, format="json")
    if cover:
        assert (replay.status_code, replay.data["code"]) == (400, "upload_limit"), replay.data
        assert key not in signed_image_store.objects
    else:
        assert replay.status_code == 200, replay.data
    holder.refresh_from_db()
    assert getattr(holder, field) == attached
    assert signed_image_store.objects[attached] == original
    assert signed_image_store.writes == ([key, attached] if cover else [key])
    world.space.refresh_from_db()
    assert world.space.storage_bytes_used == len(original[0])
