"""Flow audit 1.0.0 (FLOW-PLATFORM): a backup destination edited or retired while the journal is being written.

The serializer and the enqueue both judged a copy of the destination read before their write; the fix
re-judges on the row locked FOR UPDATE, and both take the same lock, so one of them always sees the other.
"""
import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.backup import offsite_enqueue
from apps.backup.models import BackupDestination, BackupDestinationUpload
from apps.backup.serializers_offsite import BackupDestinationSerializer
from apps.backup.services_offsite import retire_destination
from tests.backup.offsite_test_support import make_destination, offsite_bucket, stored_archive  # noqa: F401

pytestmark = pytest.mark.django_db


def test_location_edit_validated_before_the_first_journal_row_is_refused_on_save(offsite_bucket):
    destination = make_destination(offsite_bucket)
    serializer = BackupDestinationSerializer(destination, data={"bucket": "elsewhere"}, partial=True)
    assert serializer.is_valid(), serializer.errors  # no journal yet, so validation lets it through
    stored_archive()
    assert offsite_enqueue.enqueue_offsite_uploads() == 1  # the journal now addresses the old bucket
    with pytest.raises(ValidationError) as caught:
        serializer.save()
    assert "bucket" in caught.value.detail
    destination.refresh_from_db()
    assert destination.bucket == offsite_bucket


def test_edit_validated_before_a_retire_cannot_revive_or_recredential_the_retired_destination(offsite_bucket):
    destination = make_destination(offsite_bucket)
    serializer = BackupDestinationSerializer(
        destination, data={"enabled": True, "access_key_id": "new-key", "secret_access_key": "new-secret"},
        partial=True)
    assert serializer.is_valid(), serializer.errors
    retire_destination(destination.pk, None)
    with pytest.raises(ValidationError):
        serializer.save()
    destination.refresh_from_db()
    assert destination.retired_at is not None and destination.enabled is False
    assert destination.access_key_id == "" and destination.secret_access_key == ""


def test_credentials_and_retention_stay_editable_after_a_journal_exists(offsite_bucket):
    destination = make_destination(offsite_bucket)
    stored_archive()
    assert offsite_enqueue.enqueue_offsite_uploads() == 1
    serializer = BackupDestinationSerializer(
        destination, data={"retention_days": 30, "secret_access_key": "rotated"}, partial=True)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    destination.refresh_from_db()
    assert destination.retention_days == 30 and destination.get_secret_access_key() == "rotated"


def test_destination_retired_between_listing_and_journal_write_gets_no_journal_row(offsite_bucket, monkeypatch):
    destination = make_destination(offsite_bucket)
    stored_archive()
    real = offsite_enqueue.expected_facts

    def retire_then_facts(archive):  # runs after the destinations were listed, before the row is created
        BackupDestination.objects.filter(pk=destination.pk).update(retired_at=timezone.now(), enabled=False)
        return real(archive)

    monkeypatch.setattr(offsite_enqueue, "expected_facts", retire_then_facts)
    assert offsite_enqueue.enqueue_offsite_uploads() == 0
    assert not BackupDestinationUpload.objects.exists()


def test_locator_follows_the_destination_as_it_is_when_the_row_is_written(offsite_bucket, monkeypatch):
    destination = make_destination(offsite_bucket)
    stored_archive()
    real = offsite_enqueue.expected_facts

    def move_then_facts(archive):  # a journal-less destination may legally be edited at this moment
        BackupDestination.objects.filter(pk=destination.pk).update(prefix="moved-prefix")
        return real(archive)

    monkeypatch.setattr(offsite_enqueue, "expected_facts", move_then_facts)
    assert offsite_enqueue.enqueue_offsite_uploads() == 1
    assert BackupDestinationUpload.objects.get().remote_locator.startswith("moved-prefix/")
