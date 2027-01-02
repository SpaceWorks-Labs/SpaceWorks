"""backend-B22 F2: `rewrap_pii_keys` finishes a master key rotation, resumably, and says what is left (PostgreSQL)."""

import uuid
from io import StringIO

import pytest
from cryptography.fernet import Fernet
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import override_settings

from apps.audit.models import AuditLog
from apps.encryption.cache import dek_cache
from apps.encryption.models import MakerspaceEncryptionKey
from apps.encryption.services import disable_dek, get_dek, get_or_create_active_dek, rotate_dek
from apps.makerspaces.models import Makerspace
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db
COMMAND = "apps.encryption.management.commands.rewrap_pii_keys"


@pytest.fixture
def world():
    """Two spaces, one with a disabled version, all wrapped by the old master key."""
    with enabled_encryption():
        spaces = [Makerspace.objects.create(name=f"Rewrap {n}", slug=f"rewrap-{n}-{uuid.uuid4().hex[:6]}")
                  for n in range(2)]
        for space in spaces:
            get_or_create_active_dek(space.pk)
        rotate_dek(spaces[0].pk)
        disable_dek(spaces[0].pk, 1)
        actor = get_user_model().objects.create_superuser(username=f"root-{uuid.uuid4().hex[:6]}", password="x")
        old, new = settings.PII_MASTER_KEY, Fernet.generate_key().decode()
        deks = {(spaces[0].pk, 2): get_dek(spaces[0].pk, 2), (spaces[1].pk, 1): get_dek(spaces[1].pk, 1)}
        dek_cache.clear()
        yield old, new, actor, deks
        dek_cache.clear()


def _run(actor, *args):
    out, err = StringIO(), StringIO()
    failure = None
    try:
        call_command("rewrap_pii_keys", "--actor-id", str(actor.pk), *args, stdout=out, stderr=err)
    except CommandError as exc:
        failure = str(exc)
    return failure, out.getvalue() + err.getvalue() + (failure or "")


def _wrapped():
    return {row.pk: bytes(row.wrapped_dek) for row in MakerspaceEncryptionKey.objects.all()}


def test_dry_run_changes_nothing_then_the_run_moves_every_key_and_a_rerun_is_a_no_op(world):
    old, new, actor, deks = world
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=old):
        before = _wrapped()
        failure, text = _run(actor, "--dry-run")
        assert failure is None and "current=0 left=3 unreadable=0" in text and "Do not remove" in text
        assert _wrapped() == before
        failure, text = _run(actor)
        assert failure is None and "current=3 left=0 unreadable=0" in text and "can be removed" in text
        for secret in (old, new, *(dek.hex() for dek in deks.values())):
            assert secret not in text and secret not in str(list(AuditLog.objects.values_list("meta", flat=True)))
        after = _wrapped()
        assert _run(actor)[0] is None and _wrapped() == after
    assert MakerspaceEncryptionKey.objects.filter(status="disabled").count() == 1
    rows = AuditLog.objects.filter(action="encryption.dek_rewrapped")
    assert rows.count() == 3 and set(rows.values_list("actor_id", flat=True)) == {actor.pk}
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=""):
        dek_cache.clear()
        assert {key: get_dek(*key) for key in deks} == deks


def test_an_interrupted_run_reports_what_is_left_and_the_next_run_finishes(world, monkeypatch):
    old, new, actor, _deks = world
    from apps.encryption.services import rewrap_dek
    calls = []

    def flaky(*args, **kwargs):
        calls.append(args)
        if len(calls) == 2:
            raise RuntimeError(f"failure text naming {old}")
        return rewrap_dek(*args, **kwargs)

    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=old):
        monkeypatch.setattr(f"{COMMAND}.rewrap_dek", flaky)
        failure, text = _run(actor)
        assert "Do not remove" in failure and "current=2 left=1 unreadable=0" in text and old not in text
        failure, text = _run(actor)
        assert failure is None and "current=3 left=0" in text and len(calls) == 4


def test_a_wrong_previous_key_fails_closed(world):
    _old, new, actor, _deks = world
    before = _wrapped()
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=Fernet.generate_key().decode()):
        failure, text = _run(actor)
    assert "neither master key" in failure and "current=0 left=0 unreadable=3" in text
    assert _wrapped() == before


def test_an_invalid_key_or_a_non_superuser_changes_nothing(world):
    old, new, actor, _deks = world
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS="not-a-key"):
        failure, text = _run(actor)
        assert "PII_MASTER_KEY_PREVIOUS" in failure and "not-a-key" not in text
    plain = get_user_model().objects.create_user(username=f"plain-{uuid.uuid4().hex[:6]}")
    with override_settings(PII_MASTER_KEY=new, PII_MASTER_KEY_PREVIOUS=old):
        assert "active superuser" in _run(plain)[0]
    assert not AuditLog.objects.filter(action="encryption.dek_rewrapped").exists()
