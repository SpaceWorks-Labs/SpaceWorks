"""Module seeds explicitly establish the function-scoped suite's normal baseline.

Module fixtures run before tests/conftest.py's autouse fixtures. Without this,
identical builders would create opt-in modules/features off and unsigned audit
rows only in the census. Authority checks and workflow services remain real.
"""
from contextlib import contextmanager, nullcontext
from unittest.mock import patch

import pytest

from django.test import override_settings
from django.db import transaction


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """These HTTP tests must use local signatures and durable outboxes only."""
    attempts = []
    def unexpected(*args, **kwargs):
        attempts.append("outbound network attempt")
        raise AssertionError("Unexpected outbound network call in D02 HTTP census")
    monkeypatch.setattr("urllib.request.urlopen", unexpected)
    monkeypatch.setattr("requests.sessions.Session.request", unexpected)
    monkeypatch.setattr("smtplib.SMTP.connect", unexpected)
    yield attempts
    assert attempts == [], "A fail-safe handler swallowed an unexpected outbound call"


@contextmanager
def seed_context(*, transactional=False):
    from apps.audit.keys import audit_mac_key_cache, provision_audit_mac_key
    from apps.backup.models import DeploymentRecoveryState
    from apps.encryption.models import PiiGlobalWriteFence
    from apps.integrations.models_cutover import NotificationCutover
    from apps.makerspaces.capabilities import default_enabled_features
    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.module_profiles import EVERYTHING, profile_features, profile_modules
    from tests.conftest import _TEST_AUDIT_MAC_MASTER_KEY

    modules, features = Makerspace._meta.get_field("enabled_modules"), Makerspace._meta.get_field("enabled_features")
    enabled = sorted(set(default_enabled_features()) | set(profile_features(EVERYTHING)))
    # This is test isolation, not an application transaction. Match Django's
    # TestCase marker so real preparation guards still reject inner domain blocks
    # (apps.transaction_guards.in_domain_transaction).
    isolation = nullcontext() if transactional else transaction.atomic()
    if not transactional:
        isolation._from_testcase = True
    with override_settings(AUDIT_MAC_MASTER_KEY=_TEST_AUDIT_MAC_MASTER_KEY,
                           AXES_ENABLED=False, PLATFORM_STAFF_ORIGINS=["http://localhost:5000"]), \
            patch.object(modules, "default", lambda: profile_modules(EVERYTHING)), \
            patch.object(features, "default", lambda: enabled[:]), isolation:
        audit_mac_key_cache.clear()
        provision_audit_mac_key()
        PiiGlobalWriteFence.objects.get_or_create(pk=1)
        # Module-scoped HTTP builders precede the suite's singleton autouse fixture.
        # Do not reset an existing quarantine or replace the middleware.
        DeploymentRecoveryState.objects.get_or_create(pk=1)
        NotificationCutover.objects.get_or_create(pk=1, defaults={"route": "canonical", "sending_enabled": False})
        try:
            yield
        finally:
            if not transactional:
                transaction.set_rollback(True)
            audit_mac_key_cache.clear()


@pytest.fixture
def replay_world():
    """Committed encryption-on variant shared by Round 8 HTTP proofs."""
    from django.db import connection
    from tests.encryption.conftest import enabled_encryption
    from tests.census.adapters.d02_dispatch import seeded_world

    assert connection.get_autocommit() and not connection.in_atomic_block
    with enabled_encryption(), seed_context(transactional=True):
        yield seeded_world()


@pytest.fixture(autouse=True)
def print_store(monkeypatch):
    """An in-memory print/library object store (the writers' real S3 is not in the census).

    The seed-install and library-capture writers put promoted artwork through ``print_storage``; the dev stack has
    no print bucket in the isolated runner, so the real writers would answer 503 ``print_storage_unavailable``.
    Same contract as ``tests/events/programme/certificates/test_seed_installation_ev2d.py``: a put is idempotent by
    key and returns ``(size, sha256)``, a read verifies the digest.
    """
    from hashlib import sha256

    from apps.events.certificates import print_storage
    objects = {}

    def put(key, payload, mime):
        assert objects.setdefault(key, payload) == payload
        return len(payload), sha256(payload).hexdigest()

    def read(key, digest):
        if key not in objects or sha256(objects[key]).hexdigest() != digest:
            raise print_storage.PrintStorageUnavailable()
        return objects[key]

    monkeypatch.setattr(print_storage, "put", put)
    monkeypatch.setattr(print_storage, "read", read)
    monkeypatch.setattr(print_storage, "delete", lambda key: objects.pop(key, None))
    return objects
