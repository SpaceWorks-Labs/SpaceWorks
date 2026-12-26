"""servability-r4 L1 with real rows: storage refuses while an account is purged, and the sweep still ends the picture."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.inventory import public_image_storage
from apps.makerspaces import purge_object_receipts
from apps.makerspaces.account_profile import account_profile_for
from apps.makerspaces.account_profile_purge import purge_account_profile
from apps.makerspaces.models import AccountProfile, TenantPurgeObjectReceipt
from tests.makerspaces.test_member_profiles_p12 import make_space, member
from tests.purge_store_helpers import StoreClient

pytestmark = pytest.mark.django_db(transaction=True)


def test_the_picture_of_a_purged_account_goes_when_storage_answers_again(monkeypatch, settings):
    person = member(make_space("released-files")).user
    key = f"account/{person.pk}/picture.png"
    AccountProfile.objects.filter(pk=account_profile_for(person).pk).update(avatar_key=key)
    monkeypatch.setattr(public_image_storage, "delete_object", lambda _key: False)
    with transaction.atomic():
        purge_account_profile(person)
    assert TenantPurgeObjectReceipt.objects.get().object_key == key

    deleted, later = [], timezone.now() + timedelta(hours=1)
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append((bucket, key)), SimpleNamespace(absence_confirmed=True))[1])
    assert purge_object_receipts.reconcile_purge_objects(now=later) == 1
    assert deleted == [(settings.PUBLIC_IMAGE_BUCKET, key)]
    row = TenantPurgeObjectReceipt.objects.get()
    assert (row.next_reconcile_at, row.last_reconciled_at) == (purge_object_receipts.DONE, later)
    assert purge_object_receipts.reconcile_purge_objects(now=later + timedelta(days=3650)) == 0  # done for good
    with pytest.raises(DatabaseError, match="receipts are permanent"):  # the real trigger; or this file proves nothing
        row.delete()


def test_a_receipt_that_the_database_refuses_does_not_stop_the_ones_after_it(monkeypatch, settings):
    """Before, the first single file ended every run with an error, and the files of purged spaces were never reached."""
    settings.AWS_STORAGE_BUCKET_NAME = "files"
    now, deleted = timezone.now(), []
    rows = [TenantPurgeObjectReceipt.objects.create(
        source_makerspace_id_snapshot=space, storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "", bucket="files",
        object_key=f"{name}.png", next_reconcile_at=now - timedelta(minutes=minutes))
        for name, space, minutes in (("bad", 0, 3), ("face", 0, 2), ("purged", 987654, 1))]
    monkeypatch.setattr(purge_object_receipts.storage, "_client", StoreClient)
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append(key), SimpleNamespace(absence_confirmed=True))[1])
    real = purge_object_receipts._reconcile_one

    def reconcile(pk, *args, **kwargs):
        if pk == rows[0].pk:
            TenantPurgeObjectReceipt.objects.get(pk=pk).delete()  # an error from the real trigger
        return real(pk, *args, **kwargs)

    monkeypatch.setattr(purge_object_receipts, "_reconcile_one", reconcile)
    assert purge_object_receipts.reconcile_purge_objects(now=now) == 2
    assert deleted == ["face.png", "purged.png"]
    for row in rows:
        row.refresh_from_db()
    assert [row.next_reconcile_at for row in rows] == [
        now + timedelta(hours=1), purge_object_receipts.DONE, now + timedelta(hours=6)]


def test_a_person_does_not_wait_behind_a_large_purge(monkeypatch, settings):
    settings.AWS_STORAGE_BUCKET_NAME = "files"
    now, deleted = timezone.now(), []

    def receipt(key, space, minutes, checked=None):
        return TenantPurgeObjectReceipt(
            source_makerspace_id_snapshot=space, storage_endpoint=settings.AWS_S3_ENDPOINT_URL or "", bucket="files",
            object_key=key, next_reconcile_at=now - timedelta(minutes=minutes), last_reconciled_at=checked)

    TenantPurgeObjectReceipt.objects.bulk_create([
        *(receipt(f"old/{number}", 987654, 60, now - timedelta(hours=7)) for number in range(120)),
        *(receipt(f"new/{number}", 987655, 30) for number in range(120)), receipt("face", 0, 1)])
    stored = {("files", f"old/{number}") for number in range(120)}
    monkeypatch.setattr(purge_object_receipts.storage, "_client", lambda: StoreClient(stored))
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", lambda _client, *, bucket, key: (
        deleted.append(key), SimpleNamespace(absence_confirmed=True))[1])
    assert purge_object_receipts.reconcile_purge_objects(now=now) == 241
    assert deleted[0] == "face" and {key[:3] for key in deleted[1:121]} == {"new"} and len(deleted) == 241
