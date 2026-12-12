"""Round 11, lane ``ad2``, shard 2: accounts - web sessions, activity days, IP guard and remembered-device windows.

Same contract as shard 1: a persisted row in the NY scenario space, the REAL function at ``end - 1us``, ``end`` and
``end + 1us`` (the next local midnight), literals for the expectation. All entries are ``DATABASE_CASES``.
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.conf import settings

from tests.census.round11_ad2_world_census_D04 import (
    EDGE, ORIGIN, edges, freeze, no_cache, register, seed_world,
)


def session_create(case, patch):
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    world, end = seed_world(case.now), case.bounds[1]
    for at in edges(case):
        refresh = {"exp": int((at + timedelta(days=7)).timestamp())}
        freeze(patch, at)
        yield (world.actor, refresh), {}, None, None
        row = OutstandingToken.objects.get(jti=refresh["sid"])
        assert refresh["sid"].startswith("session:") and row.token == ""
        assert row.created_at == at  # stamped at the frozen instant, not a local day
        assert row.expires_at == datetime.fromtimestamp(refresh["exp"], tz=UTC)


def web_activity_day(case, patch):
    from apps.accounts import channel_activity
    from apps.accounts.models_activity import WebSessionActivityDay

    mk = seed_world(case.now)
    patch.setattr(channel_activity, "cache", no_cache())
    for at, offset in zip(edges(case), (0, 1, 1), strict=True):  # the space's own day rolls over at LOCAL midnight
        freeze(patch, at)
        yield (mk.actor, {"sid": "census-" + uuid4().hex[:8]}), {}, None, None
        stored = WebSessionActivityDay.objects.filter(user=mk.actor).order_by("-pk").first()
        assert (stored.local_day, stored.makerspace_id) == (case.date + timedelta(days=offset), mk.space.pk), at


def ip_block(case, patch):
    from apps.accounts.models import IPAutoBlock

    seconds = timedelta(seconds=settings.LOGIN_IP_BLOCK_SECONDS)
    source, first = NS(key="census-block-" + uuid4().hex[:8], network="203.0.113.0/24"), case.bounds[1] - EDGE
    freeze(patch, first)
    yield (source,), {}, first + seconds, lambda row: row.blocked_until
    freeze(patch, first + seconds - EDGE)  # still blocked: the live row is left alone
    yield (source,), {}, first + seconds, lambda row: IPAutoBlock.objects.get(pk=row.pk).blocked_until
    freeze(patch, first + seconds)  # at the instant the block is expired and renewed from now
    yield (source,), {}, first + 2 * seconds, lambda row: IPAutoBlock.objects.get(pk=row.pk).blocked_until


def ip_rule_rows(case):
    from apps.accounts.models import IPAccessRule

    world, end = seed_world(case.now), case.bounds[1]
    for cidr, action, expires in (("198.51.100.0/24", "deny", end), ("198.51.101.0/24", "deny", None),
                                  ("198.51.102.0/24", "allow", end)):
        IPAccessRule.objects.create(cidr=cidr, action=action, created_by=world.actor, expires_at=expires)


def ip_active(case, patch):
    from apps.accounts import ip_rules

    patch.setattr(ip_rules, "cache", no_cache())
    ip_rule_rows(case)
    for at, cidrs in zip(edges(case), ({"198.51.100.0/24", "198.51.101.0/24", "198.51.102.0/24"},
                                       {"198.51.101.0/24"}, {"198.51.101.0/24"}), strict=True):
        freeze(patch, at)
        yield (), {}, cidrs, lambda rules: {cidr for cidr, _, _ in rules}


def ip_decision(case, patch):
    import ipaddress

    from apps.accounts import ip_rules

    patch.setattr(ip_rules, "cache", no_cache())
    ip_rule_rows(case)
    timed, forever, allowed = (ipaddress.ip_address(value) for value in ("198.51.100.7", "198.51.101.7", "198.51.102.7"))
    for at, live in zip(edges(case), (True, False, False), strict=True):
        freeze(patch, at)
        yield (timed,), {}, ((ip_rules.IP_DENY, 1) if live else (None, None)), None
        yield (forever,), {}, (ip_rules.IP_DENY, None), None  # no expiry: denied with no retry time at every instant
        yield (allowed,), {}, ((ip_rules.IP_ALLOW, None) if live else (None, None)), None


def device_request(token):
    from apps.accounts.login_security_contract import DEVICE_COOKIE

    return NS(COOKIES={DEVICE_COOKIE: token}, META={"HTTP_USER_AGENT": "Firefox/1 Windows"})


def device_lookup(case, patch):
    from django.core import signing

    from apps.accounts import device_memory
    from apps.accounts.models import KnownDevice

    world, now = seed_world(case.now), case.now
    value = uuid4().hex
    window = timedelta(days=settings.LOGIN_REMEMBERED_DEVICE_DAYS)  # ELAPSED days, never calendar days
    row = KnownDevice.objects.create(user=world.actor, device_hmac=device_memory.device_hmac(value),
                                     last_verified_at=now - window)
    request = device_request(signing.dumps({"d": value}, salt=device_memory.SALT))
    freeze(patch, now)
    yield (request,), {}, row.pk, lambda found: found and found.pk  # exactly one window ago is still remembered
    KnownDevice.objects.filter(pk=row.pk).update(last_verified_at=now - window - EDGE)
    yield (request,), {}, None, None
    KnownDevice.objects.filter(pk=row.pk).update(last_verified_at=now, revoked_at=now)
    yield (request,), {}, None, None  # a forgotten device never answers
    yield (device_request("not-a-signed-value"),), {}, None, None


def device_remember(case, patch):
    from apps.accounts import device_memory
    from apps.accounts.models import KnownDevice

    world, end = seed_world(case.now), case.bounds[1]
    freeze(patch, end - EDGE)
    state = {}
    yield (device_request(""), world.actor), {}, (True, end - EDGE), \
        lambda out: (state.setdefault("token", out[1]) and out[2], out[0].last_verified_at)
    freeze(patch, end)  # signing again from the same device slides the row to the new instant
    yield (device_request(state["token"]), world.actor), {}, (False, end), \
        lambda out: (out[2], KnownDevice.objects.get(pk=out[0].pk).last_verified_at)
    assert KnownDevice.objects.filter(user=world.actor).count() == 1
    assert device_memory.device_id(device_request(state["token"])) is not None


def login_risk_purge(case, patch):
    from apps.accounts.login_security_contract import NETWORK_IPV4_24, RETENTION
    from apps.accounts.models import KnownDevice, KnownNetwork, SecurityAlert, WebAuthnCeremony
    from apps.accounts.models_login_risk import ALERT_KINDS

    world, end = seed_world(case.now), case.bounds[1]
    cut = {label: end - RETENTION[label][1] for label in RETENTION}
    for tag, stored in (("keep", 0), ("drop", 1)):
        shift = EDGE * stored
        KnownNetwork.objects.create(user=world.actor, granularity=NETWORK_IPV4_24, prefix_hmac=tag,
                                    last_seen=cut["accounts.KnownNetwork"] - shift)
        KnownDevice.objects.create(user=world.actor, device_hmac=tag, last_verified_at=cut["accounts.KnownDevice"] - shift)
        expires = cut["accounts.SecurityAlert#row"] - shift
        SecurityAlert.objects.create(user=world.actor, kind=ALERT_KINDS[0], nonce_digest=tag + uuid4().hex[:8],
                                     sent_at=expires - timedelta(hours=1), expires_at=expires)
        WebAuthnCeremony.objects.create(purpose="login", challenge=tag + uuid4().hex, rp_id="census.test",
                                        origin=ORIGIN, created_at=cut["accounts.WebAuthnCeremony"] - shift - timedelta(days=1),
                                        expires_at=cut["accounts.WebAuthnCeremony"] - shift)
    models = ("accounts.KnownNetwork", "accounts.KnownDevice", "accounts.SecurityAlert", "accounts.WebAuthnCeremony")
    yield (), {"now": end}, (1, 1, 1, 1), lambda counts: tuple(counts[label] for label in models)  # cutoff kept, 1us older goes
    assert (KnownNetwork.objects.count(), KnownDevice.objects.count(), SecurityAlert.objects.count(),
            WebAuthnCeremony.objects.count()) == (1, 1, 1, 1)
    yield (), {"now": end}, (0, 0, 0, 0), lambda counts: tuple(counts[label] for label in models)  # idempotent


TABLE = (
    ("accounts.web_sessions", "create_session", session_create),
    ("accounts.channel_activity", "_record_web_session_day", web_activity_day),
    ("accounts.ip_guard", "block", ip_block),
    ("accounts.ip_rules", "active_rules", ip_active),
    ("accounts.ip_rules", "decision", ip_decision),
    ("accounts.device_memory", "lookup", device_lookup),
    ("accounts.device_memory", "remember", device_remember),
    ("accounts.login_risk_retention", "purge_login_risk_state", login_risk_purge),
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)
