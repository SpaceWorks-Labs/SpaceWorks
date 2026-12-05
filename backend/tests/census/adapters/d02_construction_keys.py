"""Prepare real keys only around fixture construction, never around the HTTP call."""
from contextlib import contextmanager

from django.conf import settings
from django.db import connection


@contextmanager
def construction_keys(space):
    if not settings.PII_ENCRYPTION_ENABLED:
        yield
        return
    # local_row saves children inside atomic(). Preparing here gives those
    # saves a genuine key; a surrounding TestCase/domain block is still refused.
    assert connection.get_autocommit() and not connection.in_atomic_block
    from apps.encryption.preparation import prepare_tenants
    from apps.encryption.tenant_preparation import prepare_tenant_key, tenant_key_context
    context = prepare_tenant_key(space.pk)
    with prepare_tenants([space.pk]), tenant_key_context(context):
        yield
