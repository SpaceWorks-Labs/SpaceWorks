"""servability-r4 L1 with real rows: storage refuses while an account is purged, and the sweep still ends the picture."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import transaction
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
    assert deleted == [(settings.PUBLIC_IMAGE_BUCKET, key)] and not TenantPurgeObjectReceipt.objects.exists()
