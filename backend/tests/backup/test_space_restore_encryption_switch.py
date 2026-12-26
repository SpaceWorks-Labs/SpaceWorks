"""Encryption was switched on or off between a one-space backup and its restore. Needs PostgreSQL 16."""
import pytest
from django.db import transaction
from django.test import override_settings
from django.utils import timezone

from apps.backup.space_restore_apply import apply_space_restore
from apps.backup.space_restore_plan import SpaceRestoreError
from apps.backup.space_restore_preview import compute_preview
from apps.backup.space_restore_sealing import ensure_write_key
from apps.core.lock_order import lock_makerspace
from apps.encryption.models import PiiBlindIndex
from apps.encryption.readiness import assert_ready
from apps.encryption.search import indexed_candidates
from apps.events.models import Event, EventRegistration
from apps.hardware_requests.models import HardwareRequest
from tests.backup.space_restore_helpers import build_space_archive, fingerprint, make_user, seed_space
from tests.data_export.portable_helpers import make_space
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _apply(space, archive):
    with transaction.atomic():
        return apply_space_restore(lock_makerspace(space.pk, role="lock_only"), archive)


def _plain_space(slug):
    space, user = make_space(slug), make_user(f"{slug}-member")
    request = HardwareRequest.objects.create(
        makerspace=space, requester=user, requester_username=user.username, requester_name="Ada Lovelace",
        requester_contact_email="ada@example.test")
    event = Event.objects.create(makerspace=space, title="Workshop", created_by=user, starts_at=timezone.now(),
                                 ends_at=timezone.now() + timezone.timedelta(hours=2))
    registration = EventRegistration.objects.create(event=event, name="Ada Lovelace", email="ada@example.test")
    return space, request, registration


def _stored(row, name):
    return type(row)._base_manager.filter(pk=row.pk).values_list(name, flat=True).get()


def test_a_plain_backup_is_sealed_and_searchable_on_a_server_that_encrypts_now(tmp_path):
    with enabled_encryption():
        with override_settings(PII_ENCRYPTION_ENABLED=False):
            space, request, registration = _plain_space("switched-on")
            archive = build_space_archive(space, tmp_path / "archive")
        assert _stored(request, "requester_name") == "Ada Lovelace"
        compute_preview(space, archive)
        ensure_write_key(space.pk)
        _apply(space, archive)
        for row, name in ((request, "requester_name"), (registration, "email")):
            assert _stored(row, name).startswith("pii:gcm:v1:")
        assert HardwareRequest.objects.get(pk=request.pk).requester_name == "Ada Lovelace"
        restored = EventRegistration.objects.get(pk=registration.pk)
        assert restored.email == "ada@example.test" and restored.email_exact_hash is not None
        assert indexed_candidates(makerspace_id=space.pk, model_label="hardware_requests.HardwareRequest",
                                  field_name="requester_name", term="lovelace") == [request.pk]
        assert_ready(strict=True)


def test_a_plain_backup_stays_plain_on_a_server_that_only_still_holds_a_search_key(tmp_path):
    with enabled_encryption(), override_settings(PII_ENCRYPTION_ENABLED=False):
        space, request, _registration = _plain_space("switched-off")
        _apply(space, build_space_archive(space, tmp_path / "archive"))
        assert _stored(request, "requester_name") == "Ada Lovelace"
        assert not PiiBlindIndex.objects.filter(makerspace=space).exists()


def test_a_sealed_backup_is_refused_in_the_preview_and_in_the_run_while_encryption_is_off(tmp_path):
    with enabled_encryption():
        space, _request = seed_space("sealed-off", make_user("sealed-off-member"))
        archive, before = build_space_archive(space, tmp_path / "archive"), fingerprint(space.pk)
        with override_settings(PII_ENCRYPTION_ENABLED=False):
            for step in (compute_preview, _apply):
                with pytest.raises(SpaceRestoreError) as refused:
                    step(space, archive)
                assert refused.value.code == "archive_encryption_off"
        assert fingerprint(space.pk) == before
