"""Decision 980 (COMP-4): a notice's picture goes through the page builder's private image pipeline.

The picture is a public-page asset (WebP-normalised, metadata-stripped, storage-charged by `public_page_assets.upload`)
that is only ever served through the notice's own visibility: members-only pictures are never public.
"""
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.urls import reverse
from PIL import Image
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.makerspaces import public_page_assets as assets
from apps.makerspaces.models_page_cleanup import PublicPageObjectCleanup
from apps.makerspaces.models_public_pages import MakerspacePublicPageAsset
from apps.makerspaces.public_page_asset_cleanup import clean_object, collect_unattached
from apps.makerspaces.public_page_errors import PageConflict
from apps.notifications.models_notices import SpaceNotice
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]


def picture(name="photo.png"):
    data = BytesIO()
    Image.new("RGB", (24, 24), "white").save(data, format="PNG")
    return SimpleUploadedFile(name, data.getvalue(), content_type="image/png")


def staff_image(space, pk):
    return reverse("admin-space-notice-image", kwargs={"makerspace_id": space.pk, "pk": pk})


def member_image(space, pk):
    return reverse("member-space-notice-image", kwargs={"makerspace_id": space.pk, "pk": pk})


def public_image(space, pk):
    return reverse("public-space-notice-image", kwargs={"makerspace_slug": space.slug, "pk": pk})


@pytest.fixture
def store(monkeypatch):
    objects, freed = {}, []
    monkeypatch.setattr(assets.website_assets, "_put", lambda key, data, mime: objects.update({key: data}))
    monkeypatch.setattr(assets.website_assets, "delete_object", lambda key: objects.pop(key, None) is not False)
    monkeypatch.setattr(assets.limits, "add_storage", lambda owner, size: None)
    monkeypatch.setattr(assets.limits, "free_storage", lambda owner, size: freed.append(size))

    def serve(key):
        return HttpResponse(objects[key], content_type="image/webp")
    monkeypatch.setattr("apps.makerspaces.website_serving.private_image_response", serve)
    return objects, freed


@pytest.fixture
def world():
    space = live_space("notice-img-space", MODULE_KEYS)
    admin = make_staff(space, username="notice-img-admin")
    member = make_member(space, username="notice-img-member")
    return space, admin, authenticated_client(admin), authenticated_client(member)


def notice(client, space, **body):
    return client.post(reverse("admin-space-notices", kwargs={"makerspace_id": space.pk}),
                       {"title": "With picture", **body}, format="json").data["id"]


def attach(client, space, pk, alt="A workbench"):
    return client.post(staff_image(space, pk), {"file": picture(), "alt_text": alt}, format="multipart")


def test_upload_normalises_to_webp_charges_storage_and_audits(world, store):
    space, _, client, _ = world
    pk = notice(client, space)
    response = attach(client, space, pk)
    assert response.status_code == 201, response.content
    assert response.data["has_image"] is True and response.data["image_alt"] == "A workbench"
    row = SpaceNotice.objects.get(pk=pk)
    asset = MakerspacePublicPageAsset.objects.get(pk=row.image_asset_id)
    assert asset.object_key.endswith(".webp") and asset.alt_text == "A workbench"
    stored = store[0][asset.object_key]
    assert stored[:4] == b"RIFF" and stored[8:12] == b"WEBP"  # normalised, never the original PNG bytes
    assert AuditLog.objects.filter(makerspace=space, action="notice.image_set").count() == 1
    assert client.get(staff_image(space, pk)).status_code == 200


def test_refusals_bad_image_missing_alt_no_action_and_unknown_notice(world, store):
    space, _, client, _ = world
    pk = notice(client, space)
    junk = SimpleUploadedFile("x.png", b"not an image", content_type="image/png")
    assert client.post(staff_image(space, pk), {"file": junk, "alt_text": "x"}, format="multipart").status_code == 400
    assert client.post(staff_image(space, pk), {"file": picture(), "alt_text": ""}, format="multipart").status_code == 400
    assert client.post(staff_image(space, pk), {"alt_text": "x"}, format="multipart").status_code == 400
    assert client.post(staff_image(space, 999999), {"file": picture(), "alt_text": "x"}, format="multipart").status_code == 404
    reader = authenticated_client(make_staff(space, username="notice-img-reader", role_slug="inventory_manager"))
    assert reader.post(staff_image(space, pk), {"file": picture(), "alt_text": "x"}, format="multipart").status_code == 403
    assert not store[0] and SpaceNotice.objects.get(pk=pk).image_asset_id is None


def test_members_only_picture_is_never_public_and_everyone_picture_is(world, store):
    space, _, client, member_client = world
    private = notice(client, space, audience="members")
    shared = notice(client, space, audience="public")
    attach(client, space, private)
    attach(client, space, shared)
    anonymous = APIClient()
    assert anonymous.get(public_image(space, private)).status_code == 404  # members-only: no public picture
    assert anonymous.get(public_image(space, shared)).status_code == 200
    assert member_client.get(member_image(space, private)).status_code == 200
    assert member_client.get(member_image(space, shared)).status_code == 200
    listing = anonymous.get(reverse("public-space-notices", kwargs={"makerspace_slug": space.slug}))
    assert [row["has_image"] for row in listing.data] == [True]


def test_picture_follows_the_notice_window_removal_and_outsiders(world, store):
    space, _, client, member_client = world
    pk = notice(client, space, audience="public")
    attach(client, space, pk)
    outsider = authenticated_client(make_member(live_space("notice-img-elsewhere", MODULE_KEYS), username="notice-img-out"))
    assert outsider.get(member_image(space, pk)).status_code == 404
    assert APIClient().get(member_image(space, pk)).status_code in (401, 403)
    client.delete(reverse("admin-space-notice", kwargs={"makerspace_id": space.pk, "pk": pk}))  # remove the notice
    assert APIClient().get(public_image(space, pk)).status_code == 404
    assert member_client.get(member_image(space, pk)).status_code == 404
    assert client.get(staff_image(space, pk)).status_code == 200  # staff keep the history


def test_switch_off_hides_every_picture_route(world, store):
    space, _, client, member_client = world
    pk = notice(client, space, audience="public")
    attach(client, space, pk)
    space.enabled_features = [f for f in space.enabled_features if f != "notifications.notice_board"]
    space.save()
    assert APIClient().get(public_image(space, pk)).status_code == 404
    assert member_client.get(member_image(space, pk)).status_code == 404
    assert client.get(staff_image(space, pk)).status_code == 404


def test_detach_audits_and_the_page_builder_frees_the_bytes_once(world, store):
    space, _, client, _ = world
    pk = notice(client, space, audience="public")
    attach(client, space, pk)
    asset_id = SpaceNotice.objects.get(pk=pk).image_asset_id
    removed = client.delete(staff_image(space, pk))
    assert removed.status_code == 200 and removed.data["has_image"] is False
    assert AuditLog.objects.filter(makerspace=space, action="notice.image_cleared").count() == 1
    assert APIClient().get(public_image(space, pk)).status_code == 404
    assert MakerspacePublicPageAsset.objects.filter(pk=asset_id).exists()  # bytes are freed by the existing sweep
    assert client.delete(staff_image(space, pk)).status_code == 200  # idempotent


def test_the_page_builder_cannot_delete_or_collect_a_picture_a_notice_shows(world, store, monkeypatch):
    space, admin, client, _ = world
    pk = notice(client, space)
    attach(client, space, pk)
    asset = MakerspacePublicPageAsset.objects.get()
    version = asset.page.version
    with pytest.raises(PageConflict):
        assets.delete("makerspace", space.pk, asset.pk, actor=admin, version=version)
    # Asset metadata is immutable in the database, so age it by moving the clock instead.
    from datetime import timedelta
    from django.utils import timezone
    real_now = timezone.now
    monkeypatch.setattr(timezone, "now", lambda: real_now() + timedelta(days=2))
    assert collect_unattached("makerspace", space.pk) == 0
    client.delete(staff_image(space, pk))
    assert collect_unattached("makerspace", space.pk) == 1  # unreferenced now: swept like any other
    job = PublicPageObjectCleanup.objects.get()
    assert clean_object(job.pk) and not store[0]


def test_replacing_a_picture_keeps_only_the_new_one_referenced(world, store):
    space, _, client, _ = world
    pk = notice(client, space)
    attach(client, space, pk, alt="First")
    first = SpaceNotice.objects.get(pk=pk).image_asset_id
    attach(client, space, pk, alt="Second")
    row = SpaceNotice.objects.get(pk=pk)
    assert row.image_asset_id != first and row.image_alt == "Second"
    assert MakerspacePublicPageAsset.objects.filter(pk=first).exists()  # unreferenced, collected by the sweep
