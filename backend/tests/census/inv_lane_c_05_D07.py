"""Lane C inventory shard, part 5 (C2): the actor's own devices, passkeys and push registrations.

Importing never touches the database. Key material is generated inside the test (`passkey_helpers.SoftAuthenticator`: a fresh P-256
key and a real COSE public key) and every secret is a throw-away test value; nothing real is read. Grants come from the census'
own `account_factories.device_grant` (the helper `clients_for` already uses); the push token is sealed by `PushDevice.set_token`
and fingerprinted by the registration view's own `_fingerprint`.
"""
MARK = "d07-lane-c5"
GRANT_ROUTES = frozenset({"device-grant-detail"})
KNOWN_DEVICE_ROUTES = frozenset({"auth-device-detail"})
PASSKEY_ROUTES = frozenset({"auth-passkey-detail"})
PUSH_ROUTES = frozenset({"push-device-detail"})
# Routes whose foreign/missing answer comes from a conditional UPDATE that matches zero rows (`device_memory.forget`,
# apps/accounts/device_memory.py:143): the statement is issued, no row changes. The probe keeps the retained-row and audit-count
# equality and does not use the statement-level guard for these routes.
# Routes behind `IsDeviceAccessToken`: a browser session has no device grant, so only the native transport has a home control.
NATIVE_ONLY = frozenset({"push-device-detail"})
ZERO_ROW_UPDATES = frozenset({"auth-device-detail"})


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def _grant(world):
    from apps.accounts.models import DeviceGrant
    from tests.accounts.account_factories import device_grant
    row = DeviceGrant.objects.filter(user=world.actor).order_by("pk").first()
    return row or device_grant(world.actor, staff_makerspace_id=world.space.pk)


def _second_grant(world):
    """A grant of the actor that is NOT the native client's own (the client's grant is stamped on every request it makes)."""
    from apps.accounts.models import DeviceGrant
    from tests.accounts.account_factories import device_grant
    row = DeviceGrant.objects.filter(user=world.actor, platform="apple").first()
    return row or device_grant(world.actor, platform="apple", app_id="d07.lane.c.apple", staff_makerspace_id=world.space.pk)


def grants(operation, world):
    if operation.bare_name not in GRANT_ROUTES:
        return {}
    row = _second_grant(world)
    world.objects[row._meta.label] = row
    return {"grant_id": row.pk}


def session_detail(operation, world):
    """`device:<grant id>`: the member's own device session (the route revokes THEIR grant through `revoke_device_grant`)."""
    if operation.bare_name != "member-account-session-detail":
        return {}
    return {"session_id": f"device:{_grant(world).pk}"}


def known_device(operation, world):
    if operation.bare_name not in KNOWN_DEVICE_ROUTES:
        return {}
    from django.utils import timezone
    from apps.accounts.models import KnownDevice
    row, _created = KnownDevice.objects.get_or_create(user=world.actor, device_hmac="d" * 64, defaults={
        "ua_label": MARK, "last_verified_at": timezone.now()})
    world.objects[row._meta.label] = row
    return {"device_id": row.pk}


def passkey(operation, world):
    """A registered passkey: a fresh software authenticator's real COSE key (`rp_id` is the test deployment's)."""
    if operation.bare_name not in PASSKEY_ROUTES:
        return {}
    from apps.accounts.models import WebAuthnCredential
    from tests.accounts.passkey_helpers import SoftAuthenticator, b64
    row = WebAuthnCredential.objects.filter(user=world.actor, name=MARK).first()
    if row is None:
        for name in (MARK, MARK + "-spare"):  # two passkeys: a staff account may not remove its last factor
            authenticator = SoftAuthenticator(origin="https://d07-lane-c.example.test", rp_id="d07-lane-c.example.test")
            made = WebAuthnCredential.objects.create(
                user=world.actor, credential_id=b64(authenticator.credential_id), public_key=authenticator._cose(), sign_count=0,
                transports=["internal"], rp_id="d07-lane-c.example.test", name=name)
            row = row or made
    world.objects[row._meta.label] = row
    return {"passkey_id": row.pk}


def push_device(operation, world):
    if operation.bare_name not in PUSH_ROUTES:
        return {}
    from apps.integrations.models_push import PushDevice
    from apps.integrations.views_push import _fingerprint
    grant = _grant(world)
    provider = "apns" if grant.platform == "apple" else "fcm"
    fingerprint = _fingerprint(provider, grant.environment, MARK + str(world.space.pk))
    row = PushDevice.objects.filter(makerspace=world.space, provider=provider, environment=grant.environment,
                                    token_fingerprint=fingerprint).first()
    if row is None:
        row = PushDevice(makerspace=world.space, provider=provider, environment=grant.environment, token_fingerprint=fingerprint,
                         user=world.actor, device_grant=grant)
        row.set_token(MARK + "-test-token")
        with _admitted(world):
            row.save()
    world.objects[row._meta.label] = row
    return {"device_id": row.pk}


def personal_endpoint(operation, world):
    """A verified personal Telegram endpoint of the actor under an enabled, personal-enabled channel configuration."""
    if operation.bare_name != "contract-endpoints":
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
    with _admitted(world):
        config, _created = ChannelConfiguration.objects.get_or_create(makerspace=world.space, channel="telegram", defaults={
            "provider": "telegram", "enabled": True, "room_enabled": True, "personal_enabled": True})
        row = NotificationEndpoint.objects.filter(makerspace=world.space, user=world.actor, configuration=config).first()
        if row is None:
            row = NotificationEndpoint.objects.create(
                makerspace=world.space, user=world.actor, configuration=config, channel="telegram", provider="telegram",
                destination="12345", provider_subject="12345", identity_digest="c" * 64, integration_identity="",
                integration_generation=config.generation, verified_at=timezone.now() - timedelta(hours=1),
                consented_at=timezone.now() - timedelta(hours=1), consent_version="v1")
    world.objects[row._meta.label] = row
    return {}


def preference_facts(operation, world):
    if operation.bare_name == "contract-preferences" and operation.method == "PUT":
        return {"preferences": [{"category": "hardware_requests", "channels": ["email"], "email_fallback": True}]}
    return {}


BUILDERS = (grants, session_detail, known_device, passkey, push_device, personal_endpoint)
FACTS = (preference_facts,)
