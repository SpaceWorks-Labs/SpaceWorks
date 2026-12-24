"""backend-B06 r2 F3: no row lock is held while the upload cleanup talks to object storage."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.evidence import storage
from apps.makerspaces.models import StorageQuotaReservation
from apps.makerspaces.storage_reservation_cleanup import cleanup, sweep
from apps.makerspaces.storage_reservations import convert, reserve
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory]


def expired(slug):
    space = make_space(slug)
    key = f"items/{space.pk}/photo.png"
    row = reserve(space.pk, key, 10, bucket="private-stage", final_bucket="public-images",
                  staging_key="staging/public-images/" + key, ttl=1)
    StorageQuotaReservation.objects.filter(pk=row.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    return space, row


def provider(monkeypatch, delete):
    monkeypatch.setattr(storage, "_client", lambda: object())
    monkeypatch.setattr("apps.object_storage.delete_all_versions", delete)


CONFIRMED = SimpleNamespace(absence_confirmed=True)


def released_audits(space):
    return AuditLog.objects.filter(makerspace=space, action="storage.upload_reservation_released").count()


def test_deletion_runs_outside_any_transaction_and_a_second_worker_stands_back(monkeypatch):
    space, row = expired("b06r2-unlocked")
    seen = []

    def delete(client, *, bucket, key):
        seen.append(connection.in_atomic_block)
        if len(seen) == 1:
            assert cleanup(row.pk) is False  # the claim is live: a second worker does nothing
        return CONFIRMED

    provider(monkeypatch, delete)
    assert cleanup(row.pk) is True
    assert seen and not any(seen)
    row.refresh_from_db()
    assert (row.released, row.cleaning, row.next_attempt_at) == (True, False, None)
    assert released_audits(space) == 1


def test_a_failed_deletion_keeps_the_claim_and_the_sweep_retries(monkeypatch):
    space, row = expired("b06r2-failed")

    def broken(client, *, bucket, key):
        raise storage.StorageUnavailable()

    provider(monkeypatch, broken)
    with pytest.raises(storage.StorageUnavailable):
        cleanup(row.pk)
    row.refresh_from_db()
    assert (row.released, row.cleaning) == (False, True)
    with pytest.raises(ValidationError), transaction.atomic():  # bytes may be half gone: no attach
        convert(space, row.object_key, 10, row.kind)
    free_key = f"items/{space.pk}/unclaimed.png"
    free = reserve(space.pk, free_key, 10, bucket="private-stage", final_bucket="public-images",
                   staging_key="staging/public-images/" + free_key, ttl=3600)
    with transaction.atomic():  # the same call attaches an upload nobody claimed
        convert(space, free_key, 10, free.kind)
    free.refresh_from_db()
    assert free.converted

    provider(monkeypatch, lambda client, **kwargs: CONFIRMED)
    assert sweep() == 1
    row.refresh_from_db()
    assert row.released and not row.cleaning and released_audits(space) == 1


def test_a_worker_that_dies_is_retried_only_after_its_lease(monkeypatch):
    space, row = expired("b06r2-crashed")

    class Died(BaseException):
        pass

    def die(client, **kwargs):
        raise Died

    provider(monkeypatch, die)
    with pytest.raises(Died):
        cleanup(row.pk)
    provider(monkeypatch, lambda client, **kwargs: CONFIRMED)
    assert sweep() == 0
    row.refresh_from_db()
    assert row.cleaning and not row.released and row.next_attempt_at > timezone.now()

    StorageQuotaReservation.objects.filter(pk=row.pk).update(next_attempt_at=timezone.now())
    assert sweep() == 1
    row.refresh_from_db()
    assert row.released and released_audits(space) == 1
