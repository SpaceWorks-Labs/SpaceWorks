"""Keys can be replaced in a closed space, never while its data is being copied or after it has moved."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.encryption.models import KeyRotationJob, MakerspaceEncryptionKey, RetiredPublishableKey
from apps.encryption.publishable_keys import rotate_publishable_key
from apps.encryption.rotation import start_dek_rotation
from apps.makerspaces.models import Makerspace
from apps.space_controls.models import SpaceControlState
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from tests.encryption.conftest import enabled_encryption
from tests.encryption.test_key_rotation import _space_with_requests, _superadmin

pytestmark = pytest.mark.django_db
Gate = SourceMigrationGate.State


def _space(pk, **values):
    Makerspace.objects.filter(pk=pk).update(**values)


def _suspended(space):
    _space(space.pk, lifecycle_state=Makerspace.LifecycleState.SUSPENDED)


def _archived(space):
    _space(space.pk, archived_at=timezone.now())


def _read_only(space):
    SpaceControlState.objects.update_or_create(makerspace=space, defaults={
        "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL})


def _gate(state):
    return lambda space: SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": state, "owner_id": uuid4(), "heartbeat_at": timezone.now(),
        "lease_expires_at": timezone.now() + timedelta(hours=1)})


@pytest.mark.parametrize("close", [_suspended, _archived, _read_only], ids=["suspended", "archived", "read_only"])
@pytest.mark.parametrize("emergency", [False, True], ids=["rotation", "emergency"])
def test_a_closed_space_still_gets_a_new_key(close, emergency):
    with enabled_encryption():
        space, _rows = _space_with_requests(1)
        actor = _superadmin()
        close(space)
        start_dek_rotation(actor, space, emergency=emergency)
        assert MakerspaceEncryptionKey.objects.get(makerspace=space, status="active").version == 2


@pytest.mark.parametrize("close,says", [
    (_gate(Gate.DRAINING), "being copied"), (_gate(Gate.QUIESCED), "being copied"),
    (_gate(Gate.MIGRATED_OUT), "moved to another server"),
    (lambda space: _space(space.pk, lifecycle_state=Makerspace.LifecycleState.IMPORTING), "being copied"),
], ids=["draining", "quiesced", "moved", "importing"])
@pytest.mark.parametrize("emergency", [False, True], ids=["rotation", "emergency"])
def test_no_new_key_while_the_data_is_copied_or_after_it_moved(close, says, emergency):
    with enabled_encryption():
        space, _rows = _space_with_requests(1)
        actor = _superadmin()
        close(space)
        with pytest.raises(ValidationError, match=says):
            start_dek_rotation(actor, space, emergency=emergency)
        assert MakerspaceEncryptionKey.objects.get(makerspace=space, status="active").version == 1
        assert not KeyRotationJob.objects.filter(makerspace=space).exists()


@pytest.mark.parametrize("close", [_suspended, _archived, _read_only], ids=["suspended", "archived", "read_only"])
def test_a_closed_space_still_gets_a_new_browser_key(close):
    space, actor = _browser_key_space()
    old = space.public_api_key
    close(space)
    rotate_publishable_key(actor, space)
    assert Makerspace.objects.get(pk=space.pk).public_api_key != old
    assert RetiredPublishableKey.objects.get(makerspace=space).key == old
    assert AuditLog.objects.filter(action="makerspace.public_api_key_rotated", makerspace=space).count() == 1


@pytest.mark.parametrize("close,says", [
    (_gate(Gate.DRAINING), "being copied"), (_gate(Gate.QUIESCED), "being copied"),
    (_gate(Gate.MIGRATED_OUT), "moved to another server"),
    (lambda space: _space(space.pk, lifecycle_state=Makerspace.LifecycleState.IMPORTING), "being copied"),
], ids=["draining", "quiesced", "moved", "importing"])
def test_no_new_browser_key_while_the_data_is_copied_or_after_it_moved(close, says):
    space, actor = _browser_key_space()
    old = space.public_api_key
    close(space)
    with pytest.raises(ValidationError, match=says):
        rotate_publishable_key(actor, space)
    assert Makerspace.objects.get(pk=space.pk).public_api_key == old
    assert not RetiredPublishableKey.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(action="makerspace.public_api_key_rotated", makerspace=space).exists()


def test_a_move_carries_no_browser_key():
    from apps.data_export.classification_r2_l8 import OMITTED_MODELS
    from apps.tenant_migration.omitted_fields import FRESH, OMITTED_FIELD_RECONSTRUCTIONS

    assert "encryption.RetiredPublishableKey" in OMITTED_MODELS
    assert OMITTED_FIELD_RECONSTRUCTIONS[("makerspaces.Makerspace", "public_api_key")] == FRESH


def _browser_key_space():
    return Makerspace.objects.create(name="Browser key", slug=f"browser-key-{uuid4().hex[:8]}"), _superadmin()
