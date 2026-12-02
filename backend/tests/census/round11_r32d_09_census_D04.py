"""Round 32 lane D shard 09 (decisions 627, 760, 1016): browser wake-up delivery (persisted world of ``tests/notifications/test_browser_firebase_durable.py``), real function bodies.

* ``browser_firebase_delivery._claim``    a registration whose lease ``wake_retry_at`` is in the future (STRICT: ``> now``) is not claimable; at the lease instant it is, and the new lease is
  ``now + CLAIM_SECONDS`` (120 elapsed seconds)
* ``browser_firebase_delivery._deliver``  a transient provider error re-leases for 60 elapsed seconds; an invalid token revokes the registration at the call instant and clears the lease
Registrations are written from workers outside an atomic block, so both cases run as ``TRANSACTIONAL_CASES``.
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key


def _world(patch):
    from apps.integrations.models_push import PlatformPushSettings
    from apps.notifications import browser_firebase_delivery as delivery
    from apps.notifications.models_browser_firebase import BrowserFirebaseInstallation, BrowserFirebaseRegistration
    from tests.analytics_l25.helpers import manager, space
    target = space()
    actor = manager(target)
    PlatformPushSettings.objects.update_or_create(pk=1, defaults={"fcm_service_account": "configured"})
    fid = uuid4().hex + uuid4().hex
    BrowserFirebaseInstallation.objects.create(user=actor, fid_hmac=fid)
    row = BrowserFirebaseRegistration.objects.create(makerspace=target, user=actor, project_id="test-project", fid_hmac=fid, fid_ciphertext="encrypted", active=True, wake_pending_seq=1)
    patch.setattr(delivery, "effective", lambda *_: {"configured": True, "config": {"project_id": "test-project"}})
    patch.setattr(delivery, "module_enabled", lambda *_: True)
    patch.setattr(delivery, "feature_enabled", lambda *_: True)
    patch.setattr(delivery, "personal_space", lambda *_: target)
    patch.setattr(BrowserFirebaseRegistration, "get_fid", lambda self: "fid")
    return delivery, row


def _set(row, **columns):
    type(row).objects.filter(pk=row.pk).update(**columns)
    row.refresh_from_db()


def claim(case, patch):
    delivery, row = _world(patch)
    lease = case.bounds[1]
    for at, taken in ((lease - EDGE, False), (lease, True), (lease + EDGE, True)):
        _set(row, wake_retry_at=lease, wake_sent_seq=0)
        freeze(patch, at)
        got = delivery._claim(row, row.pk)
        assert (got is not None) is taken, (case.name, at)
        row.refresh_from_db()
        assert row.wake_retry_at == (at + timedelta(seconds=delivery.CLAIM_SECONDS) if taken else lease), (case.name, at)
    _set(row, wake_retry_at=None)
    freeze(patch, lease)
    assert delivery._claim(row, row.pk) is not None, case.name


def deliver(case, patch):
    from apps.integrations.push_fcm import PushProviderError
    delivery, row = _world(patch)
    for at in edges(case):
        for invalid in (False, True):
            _set(row, active=True, revoked_at=None, wake_retry_at=None, wake_sent_seq=0)
            freeze(patch, at)

            def refuse(*args, **kwargs):
                raise PushProviderError("provider refused", invalid_token=invalid)
            patch.setattr(delivery, "send_inbox_hint", refuse)
            assert delivery._deliver(row.pk) is False
            row.refresh_from_db()
            if invalid:
                assert not row.active and row.revoked_at == at and row.wake_retry_at is None, (case.name, at)
            else:
                assert row.active and row.revoked_at is None and row.wake_retry_at == at + timedelta(seconds=60), (case.name, at)


_D = "notifications.browser_firebase_delivery"
CASES = {key(_D, "_claim"): claim, key(_D, "_deliver"): deliver}
TRANSACTIONAL_CASES = set(CASES)
