"""Round 11, lane ``ad``, shape 2 (decision 760): persisted-row liveness and stamping, driven by a table.

A stored row carries an absolute instant (``expires_at`` / ``blocked_until`` / ``last_seen``) in the New York
scenario world; the REAL function runs with the clock at ``end - 1us``, ``end`` and ``end + 1us`` and the outcome
is compared with literals: live strictly before the instant, dead at and after it. A "stamp" function must write
exactly the frozen instant (no local-day derivation) and leave other rows alone. A 90-day or 7-day window is
ELAPSED time, so DST inside the span never moves it. All entries are ``DATABASE_CASES``.
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.test import RequestFactory

from tests.census.ad_common_census_D04 import DAY, edges, freeze, register
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE


def active_block(case, patch):
    from apps.accounts.models import IPAutoBlock

    end = case.bounds[1]
    IPAutoBlock.objects.create(ip_key="census-live", network="203.0.113.0/24", blocked_until=end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        yield (NS(key="census-live"),), {}, live, lambda row: row is not None
        yield (NS(key="census-other"),), {}, False, lambda row: row is not None
    yield (NS(key=""),), {}, None, None


def rules_from_database(case, patch):
    from apps.accounts.models import IPAccessRule

    world, end = seed_world(case.now), case.bounds[1]
    for cidr, expires in (("198.51.100.0/24", end), ("198.51.101.0/24", None)):
        IPAccessRule.objects.create(cidr=cidr, action="deny", created_by=world.actor, expires_at=expires)
    for at, rules in zip(edges(case), ({"198.51.100.0/24", "198.51.101.0/24"}, {"198.51.101.0/24"},
                                       {"198.51.101.0/24"}), strict=True):
        freeze(patch, at)
        yield (), {}, rules, lambda rows: {cidr for cidr, _, _ in rows}


def alert_live(case, patch):
    from apps.accounts.models_login_risk import ALERT_KINDS, SecurityAlert
    from apps.accounts.security_alerts import nonce_digest
    from apps.accounts.security_not_me import SecurityAlertUsed

    world, end = seed_world(case.now), case.bounds[1]
    alert = SecurityAlert.objects.create(user=world.actor, kind=ALERT_KINDS[0], nonce_digest=nonce_digest("census"),
                                         sent_at=case.bounds[0], expires_at=end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        yield (alert.pk, "census"), {}, (True if live else SecurityAlertUsed), lambda row: row is not None


def invitation_open(case, patch):
    from apps.accounts.models_staff_invitations import StaffInvitation
    from apps.accounts.staff_invitation_acceptance import digest
    from rest_framework.exceptions import ValidationError

    world, end = seed_world(case.now), case.bounds[1]
    StaffInvitation.objects.create(makerspace=world.space, role=world.space.roles.first(), created_by=world.actor,
                                   email_ciphertext="x", token_digest=digest("census"), expires_at=end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        yield ("census", world.space.slug), {}, (True if live else ValidationError), lambda row: row is not None


def mfa_challenge(case, patch):
    from apps.accounts.mfa_challenges import digest
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.passkeys.assertion import PasskeyFailed

    world, end = seed_world(case.now), case.bounds[1]
    MFAChallenge.objects.create(user=world.actor, token_digest=digest("census"), credential_fingerprint="f",
                                auth_generation="g", mfa_version=uuid4(), expires_at=end)
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        yield ("census",), {}, (True if live else PasskeyFailed), lambda row: row is not None


def device_row(world, start, label="census"):
    from apps.accounts.models import KnownDevice

    return KnownDevice.objects.create(user=world.actor, device_hmac=label, last_verified_at=start)


def device_forget(case, patch):
    from apps.accounts.models import KnownDevice

    world, stranger = seed_world(case.now), seed_world(case.now)
    start, end = case.bounds
    row, foreign = device_row(world, start), device_row(stranger, start)
    freeze(patch, end - EDGE)
    yield (stranger.actor, row.pk), {}, False, None  # another account's device is never mine
    yield (world.actor, row.pk), {}, True, None
    assert KnownDevice.objects.get(pk=row.pk).revoked_at == end - EDGE
    assert KnownDevice.objects.get(pk=foreign.pk).revoked_at is None
    yield (world.actor, row.pk), {}, False, None  # already revoked


def device_revoke_all(case, patch):
    from apps.accounts.models import KnownDevice

    world = seed_world(case.now)
    start, end = case.bounds
    first, second = device_row(world, start, "a"), device_row(world, start, "b")
    freeze(patch, end - EDGE)
    yield (world.actor,), {"keep": first}, 1, None
    assert KnownDevice.objects.get(pk=second.pk).revoked_at == end - EDGE
    assert KnownDevice.objects.get(pk=first.pk).revoked_at is None
    yield (world.actor,), {"now": end}, 1, None
    assert KnownDevice.objects.get(pk=first.pk).revoked_at == end


def device_restore(case, patch):
    from apps.accounts.models import KnownDevice

    world = seed_world(case.now)
    start, end = case.bounds
    row = device_row(world, start)
    KnownDevice.objects.filter(pk=row.pk).update(revoked_at=start)
    freeze(patch, end)
    yield (row,), {}, None, None
    stored = KnownDevice.objects.get(pk=row.pk)
    assert stored.revoked_at is None and stored.last_verified_at == end
    yield (None,), {}, None, None


def network_request(address="203.0.113.9"):
    return RequestFactory().get("/", REMOTE_ADDR=address)


def network_familiar(case, patch):
    from apps.accounts.login_risk_networks import WINDOW, network_of, prefix_hmac
    from apps.accounts.models import KnownNetwork

    world, now = seed_world(case.now), case.now
    request = network_request()
    granularity, network = network_of(request)
    row = KnownNetwork.objects.create(user=world.actor, granularity=granularity,
                                      prefix_hmac=prefix_hmac(granularity, network), last_seen=now - WINDOW)
    freeze(patch, now)
    yield (world.actor, request), {}, True, None  # exactly one window ago is still familiar
    KnownNetwork.objects.filter(pk=row.pk).update(last_seen=now - WINDOW - EDGE)
    yield (world.actor, request), {}, False, None
    yield (seed_world(now).actor, request), {}, False, None  # another account never inherits familiarity


def network_remember(case, patch):
    from apps.accounts.models import KnownNetwork

    world = seed_world(case.now)
    freeze(patch, case.bounds[1])
    yield (world.actor, network_request()), {}, "203.0.113.0/24", None
    assert list(KnownNetwork.objects.filter(user=world.actor).values_list("last_seen", flat=True)) == [case.bounds[1]]
    freeze(patch, case.bounds[1] + DAY)
    yield (world.actor, network_request()), {}, "203.0.113.0/24", None
    assert KnownNetwork.objects.filter(user=world.actor).count() == 1


def expire_alerts(case, patch):
    from apps.accounts.models_login_risk import ALERT_KINDS, SecurityAlert
    from apps.accounts.security_alerts import nonce_digest

    world = seed_world(case.now)
    start, end = case.bounds
    open_row = SecurityAlert.objects.create(user=world.actor, kind=ALERT_KINDS[0], nonce_digest=nonce_digest("a"),
                                            sent_at=start, expires_at=end)
    used = SecurityAlert.objects.create(user=world.actor, kind=ALERT_KINDS[0], nonce_digest=nonce_digest("b"),
                                        sent_at=start, expires_at=end, used_at=start)
    freeze(patch, end - EDGE)
    yield (world.actor,), {}, 1, None
    assert SecurityAlert.objects.get(pk=open_row.pk).used_at == end - EDGE
    assert SecurityAlert.objects.get(pk=used.pk).used_at == start  # a spent link keeps its original instant
    yield (world.actor,), {"now": end}, 0, None


def staged(end, **extra):
    from apps.backup.managed.models_staging import ManagedStagedObject

    return ManagedStagedObject.objects.create(owner=extra.pop("owner", uuid4()), label=extra.pop("label", "census"),
                                              identity={}, object_key="census/" + uuid4().hex, expires_at=end,
                                              available=True, **extra)


def staging_latest(case, patch):
    end, owner = case.bounds[1], uuid4()
    row = staged(end, owner=owner, selected=True)
    staged(end + DAY, owner=uuid4(), selected=True)  # another owner never answers
    for at, want in zip(edges(case), ("cloud-stage:" + str(row.pk), None, None), strict=True):
        freeze(patch, at)
        yield (owner, "census"), {}, want, None


def staging_select(case, patch):
    from apps.backup.managed.models_staging import ManagedStagedObject

    end = case.bounds[1]
    for at, ok in zip(edges(case), (True, False, False), strict=True):
        row = staged(end)
        freeze(patch, at)
        locator = "cloud-stage:" + str(row.pk)
        yield (locator,), {}, (None if ok else ValueError), None
        assert ManagedStagedObject.objects.get(pk=row.pk).selected is ok


def staging_retire(case, patch):
    from apps.backup.managed.models_staging import ManagedStagedObject

    end = case.bounds[1]
    row = staged(end)
    freeze(patch, end)
    yield ("cloud-stage:" + str(row.pk),), {}, None, None
    assert ManagedStagedObject.objects.get(pk=row.pk).delete_requested_at == end
    freeze(patch, end + DAY)  # a retired row keeps its first instant
    yield ("cloud-stage:" + str(row.pk),), {}, None, None
    assert ManagedStagedObject.objects.get(pk=row.pk).delete_requested_at == end


def staging_retire_owner(case, patch):
    from apps.backup.managed.models_staging import ManagedStagedObject

    end, owner = case.bounds[1], uuid4()
    mine, other = staged(end, owner=owner), staged(end)
    freeze(patch, end)
    yield (owner,), {}, None, None
    assert ManagedStagedObject.objects.get(pk=mine.pk).delete_requested_at == end
    assert ManagedStagedObject.objects.get(pk=other.pk).delete_requested_at is None


TABLE = (
    ("accounts.ip_guard", "active_block", active_block),
    ("accounts.ip_rules", "_load_from_database", rules_from_database),
    ("accounts.security_not_me", "_live", alert_live),
    ("accounts.staff_invitation_acceptance", "_open", invitation_open),
    ("accounts.passkeys.assertion", "_live_challenge", mfa_challenge),
    ("accounts.device_memory", "forget", device_forget),
    ("accounts.device_memory", "revoke_all", device_revoke_all),
    ("accounts.device_memory", "restore", device_restore),
    ("accounts.login_risk_networks", "is_familiar", network_familiar),
    ("accounts.login_risk_networks", "remember", network_remember),
    ("accounts.security_not_me", "expire_outstanding", expire_alerts),
    ("backup.managed.staging", "latest", staging_latest),
    ("backup.managed.staging", "select", staging_select),
    ("backup.managed.staging", "retire", staging_retire),
    ("backup.managed.staging", "retire_owner", staging_retire_owner),
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)
