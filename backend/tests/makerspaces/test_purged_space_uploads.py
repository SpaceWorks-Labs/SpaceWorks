"""servability-r4 F1: a person's picture outlives the space it was uploaded through."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.evidence import storage
from apps.makerspaces import purge_object_receipts
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.lifecycle_purge import purge
from apps.makerspaces.models import AccountProfile, Makerspace, MakerspaceMembership, MakerspaceRole
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from apps.makerspaces.tasks import cleanup_public_page_assets_task
from tests.makerspaces.test_member_profiles_p12 import make_space, member
from tests.purge_store_helpers import StoreClient

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_upload_clean_up_keeps_the_picture_of_a_member_elsewhere(settings, monkeypatch):
    first, second = make_space("uploads-a"), make_space("uploads-b")
    person = member(first).user
    MakerspaceMembership.objects.create(
        user=person, makerspace=second, role=MakerspaceMembership.Role.CUSTOM, status="active",
        assigned_role=MakerspaceRole.objects.get(makerspace=second, slug="member"))
    kept, free = (f"member/{first.pk}/{name}.png" for name in ("face", "nobody"))
    AccountProfile.objects.filter(pk=account_profile_for(person).pk).update(avatar_key=kept)
    for key in (kept, free):
        StorageQuotaReservation.objects.create(
            makerspace_id=first.pk, object_key=key, final_key=key, staging_key=f"staging/public-images/{key}",
            bucket=settings.AWS_STORAGE_BUCKET_NAME, final_bucket=settings.PUBLIC_IMAGE_BUCKET, kind="public_image",
            storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "", size_bytes=1, converted=True,
            expires_at=timezone.now() - timedelta(days=1))
    store = {(settings.PUBLIC_IMAGE_BUCKET, key) for key in (kept, free)}

    def delete(_client, *, bucket, key, **_more):
        store.discard((bucket, key))
        return SimpleNamespace(absence_confirmed=True)

    monkeypatch.setattr(storage, "_client", lambda: StoreClient(store))
    monkeypatch.setattr("apps.object_storage.delete_all_versions", delete)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", delete)
    Makerspace.objects.filter(pk=first.pk).update(archived_at=timezone.now())
    actor = User.objects.create_superuser(username="uploads-root")
    purge(Makerspace.objects.get(pk=first.pk), actor)
    cleanup_public_page_assets_task()

    assert StorageQuotaReservation.objects.filter(makerspace_id=first.pk, released=True).count() == 2  # the sweep ran
    assert store == {(settings.PUBLIC_IMAGE_BUCKET, kept)}
