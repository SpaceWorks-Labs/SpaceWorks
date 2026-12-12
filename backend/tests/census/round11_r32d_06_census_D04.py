"""Round 32 lane D shard 06 (decisions 627, 760, 1016): scoped-PII key claims and the write fence (``tests/encryption/account_scope`` world), real function bodies.

* ``account_services.prepare_account_key`` / ``rotate_account_key``  the preparation claim lives 60 ELAPSED seconds (observed on the fence while the broker wraps), and a foreign claim blocks a second
  creator only while ``claim_expires_at > now`` (strict: at the expiry instant the claim is dead and the call proceeds, one microsecond earlier it is refused as still preparing)
* ``write_fence._close_rows`` (through ``close_makerspace``)  ``closed_at`` is the call instant, ``opened_at`` is cleared, a second close is refused
* ``rekey_tasks.advance_key_jobs_task``  (no database) reads no clock; a remainder re-queues itself in 5 s, a missing broker is swallowed, the remainder is returned
Account-key rows are mandatory-encrypted, so the two key cases run outside an atomic block (``TRANSACTIONAL_CASES``).
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _owner(patch):
    from cryptography.fernet import Fernet
    from django.conf import settings
    from apps.accounts.models import User
    for name, value in (("ACCOUNT_SAVED_DETAILS_ENABLED", True), ("ACCOUNT_PII_KEY_BROKER", "local"), ("ACCOUNT_PII_MASTER_KEY", Fernet.generate_key().decode()),
                        ("ACCOUNT_PII_MASTER_KEY_PREVIOUS", ""), ("PII_ENCRYPTION_ENABLED", False)):
        patch.setattr(settings, name, value, raising=False)
    return User.objects.create_user(username="r32d-" + uuid4().hex[:12])


def _watch_claim(patch, seen):
    from apps.encryption import account_services as service
    from apps.encryption.account_models import PiiAccountWriteFence
    from apps.encryption.account_readiness import get_broker
    broker = get_broker()
    create = broker.create_dek

    def wrap(user_id, version):
        seen.append(PiiAccountWriteFence.objects.get(user_id=user_id).claim_expires_at)
        return create(user_id, version)
    patch.setattr(broker, "create_dek", wrap)
    patch.setattr(service, "get_broker", lambda *_: broker)


def _foreign_claim(user, expires):
    from apps.encryption.account_models import PiiAccountWriteFence
    PiiAccountWriteFence.objects.filter(user_id=user.pk).update(claim_id=uuid4(), claim_expires_at=expires)


def _unclaim(user):
    from apps.encryption.account_models import PiiAccountWriteFence
    PiiAccountWriteFence.objects.filter(user_id=user.pk).update(claim_id=None, claim_expires_at=None)


def prepare(case, patch):
    from apps.encryption import account_services as service
    from apps.encryption.account_models import AccountPiiKey, PiiAccountWriteFence
    expires = case.bounds[1]
    for at in edges(case):
        user, seen = _owner(patch), []
        _watch_claim(patch, seen)
        freeze(patch, at)
        service.prepare_account_key(user.pk)
        assert seen == [at + timedelta(seconds=60)], (case.name, at)
    user = _owner(patch)
    _watch_claim(patch, [])
    PiiAccountWriteFence.objects.get_or_create(user_id=user.pk)
    _foreign_claim(user, expires)
    freeze(patch, expires - EDGE)
    with pytest.raises(service.AccountKeyPreparing):
        service.prepare_account_key(user.pk)
    freeze(patch, expires)
    service.prepare_account_key(user.pk)
    assert AccountPiiKey.objects.filter(user=user, status="active").count() == 1, case.name


def rotate(case, patch):
    from apps.encryption import account_services as service
    from apps.encryption.account_models import AccountPiiKey
    expires = case.bounds[1]
    for at in edges(case):
        user, seen = _owner(patch), []
        freeze(patch, at - timedelta(days=1))
        service.prepare_account_key(user.pk)
        _watch_claim(patch, seen)
        freeze(patch, at)
        service.rotate_account_key(user.pk, user)
        assert seen == [at + timedelta(seconds=60)] and AccountPiiKey.objects.filter(user=user).count() == 2, (case.name, at)
    user = _owner(patch)
    freeze(patch, expires - timedelta(days=1))
    service.prepare_account_key(user.pk)
    _watch_claim(patch, [])
    _foreign_claim(user, expires)
    freeze(patch, expires - EDGE)
    with pytest.raises(service.AccountKeyPreparing):
        service.rotate_account_key(user.pk, user)
    freeze(patch, expires)
    service.rotate_account_key(user.pk, user)
    assert AccountPiiKey.objects.filter(user=user).count() == 2, case.name


def close_rows(case, patch):
    from django.contrib.auth import get_user_model
    from apps.encryption.models import PiiMakerspaceWriteFence
    from apps.encryption.write_fence import PiiWriteFenced, close_makerspace, reopen
    from apps.makerspaces.models import Makerspace
    for at in edges(case):
        space = Makerspace.objects.create(name="Fence", slug="r32d-" + uuid4().hex[:10])
        actor = get_user_model().objects.create_user(username="r32d-" + uuid4().hex[:10])
        freeze(patch, at)
        operation = close_makerspace(space.pk, "r32d", actor.pk)
        row = PiiMakerspaceWriteFence.objects.get(makerspace=space)
        assert row.closed_at == at and row.opened_at is None and row.operation_id == operation and row.actor_id == actor.pk, (case.name, at)
        freeze(patch, at + timedelta(hours=1))
        with pytest.raises(PiiWriteFenced):
            close_makerspace(space.pk, "r32d", actor.pk)
        row.refresh_from_db()
        assert row.closed_at == at, (case.name, "a refused close never re-stamps")
        reopen(operation, actor.pk)


def key_task(case, patch):
    from django.utils import timezone
    from apps.encryption import rekey_tasks as module
    clock, queued = [], []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    remaining = [0]
    patch.setattr(module, "advance_running", lambda: remaining[0])
    patch.setattr(module.advance_key_jobs_task, "apply_async", lambda **kwargs: queued.append(kwargs))
    assert module.advance_key_jobs_task.run() == 0 and queued == []
    remaining[0] = 3
    assert module.advance_key_jobs_task.run() == 3 and queued == [{"countdown": 5}]

    def no_broker(**kwargs):
        raise RuntimeError("no broker")
    patch.setattr(module.advance_key_jobs_task, "apply_async", no_broker)
    assert module.advance_key_jobs_task.run() == 3 and clock == [], case.name


_E = "encryption."
CASES = {
    key(_E + "account_services", "prepare_account_key"): prepare,
    key(_E + "account_services", "rotate_account_key"): rotate,
    key(_E + "write_fence", "_close_rows"): close_rows,
    key(_E + "rekey_tasks", "advance_key_jobs_task"): key_task,
}
TRANSACTIONAL_CASES = {key(_E + "account_services", "prepare_account_key"), key(_E + "account_services", "rotate_account_key")}
DATABASE_CASES = {key(_E + "write_fence", "_close_rows")}
