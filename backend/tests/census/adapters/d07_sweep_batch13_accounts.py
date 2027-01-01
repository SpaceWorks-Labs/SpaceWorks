"""Exercise the credentials that authorize batch 13's account endpoints."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from tests.census.inventory_census_D07 import answer, send


ATTACH = {"auth-email-verification-confirm", "auth-email-verification-resend",
          "auth-phone-link-confirm", "auth-phone-link-start", "auth-phone-unlink"}
DEVICE = {"device-attestation-challenge", "device-passkey-options", "device-refresh"}
PUBLIC = {"auth-claim-redeem", "auth-forgot-password", "auth-member-sign-up", "auth-phone-login-start"}
PHONE = {name for name in ATTACH | PUBLIC if name.startswith("auth-phone-")}
REFUSAL = (403, "permission_denied")


def handles(op):
    return (op.method == "POST" and op.bare_name in (ATTACH | DEVICE | PUBLIC) - {"auth-phone-unlink"}
            or (op.bare_name, op.method) == ("auth-phone-unlink", "DELETE"))


@contextmanager
def deployment(name, settings):
    # 1290 sweep: configure test mail/SMS and capture only provider delivery; backend/apps/integrations/email.py:134-153 and backend/apps/accounts/services_phone.py:69-123
    from cryptography.fernet import Fernet
    from apps.accounts.models_login_methods import PlatformLoginMethods
    from apps.integrations.models_email import PlatformEmailSettings
    from apps.integrations.models_sms import PlatformSmsSettings

    sent = []
    if name == "auth-forgot-password":
        settings.DEBUG = True
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        settings.EMAIL_PROVIDER = ""
        PlatformEmailSettings.objects.filter(pk=1).update(email_provider="")
    if name == "auth-member-sign-up":
        PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"self_registration_enabled": True})
    if name in PHONE:
        if not settings.API_CLIENT_ENC_KEY:  # the actors' second factor is sealed with the key that is already there
            settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
        PlatformLoginMethods.objects.update_or_create(pk=1, defaults={"phone_enabled": True})
        sms = PlatformSmsSettings.load()
        sms.is_enabled, sms.provider = True, "twilio"
        sms.account_sid, sms.from_number = "AC_d07", "+15005550006"
        sms.set_auth_token("d07-sms-token")
        sms.save()
    with patch("apps.accounts.services_registration.send_email_verification_otp",
               side_effect=lambda email, code: sent.append((email, code)) or True), \
            patch("apps.accounts.services_phone.send_sms",
                  side_effect=lambda *, to, body: sent.append({"to": to, "body": body}) or True):
        yield sent


def success(op, client, body=None):
    from tests.census.assertions_census_D07 import require_success

    return require_success(op, send(client, op, body=body)).data


def prove_identity(client, actor, password):
    """The real step-up on this client's own session: unlinking a way to sign in asks for it."""
    from django.utils import timezone
    from apps.accounts.mfa_crypto import totp
    from apps.accounts.models_mfa import UserMFA
    from apps.makerspaces.secrets import decrypt_value

    body = {"password": password}
    row = UserMFA.objects.filter(user=actor, enabled_at__isnull=False).first()
    if row is not None:
        step = max(int(timezone.now().timestamp() // 30), row.last_step + 1)
        body["code"] = totp(decrypt_value(row.secret), step)
    response = client.post("/api/v1/auth/reauth", body, format="json")
    assert response.status_code == 200 and response.data["verified"], response.data


def claim_redemption(op, client, world, role):
    from django.db import transaction
    # 1290 sweep: redeem a fresh staff-issued claim against a credential-free walk-in in the public tenant; backend/apps/accounts/views_claim.py:41-73 and services_claim.py:74-135
    from apps.accounts.models import User
    from apps.accounts.claim_tokens import ClaimAccessToken
    from apps.accounts.services_claim import issue_claim_code
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.accounts.account_factories import make_membership

    with boundary_tenant_write(world.home.pk):
        walk_in = User.objects.create_user(username=f"d07-claim-{role}", is_walk_in=True)
        membership = make_membership(walk_in, world.home)
        issued = issue_claim_code(actor=world.actors["space_manager"], makerspace_id=world.home.pk,
                                  membership_id=membership.pk)
    body = {"code": issued.code, "makerspace_slug": world.home.slug}
    from django.utils import timezone
    from tests.census.assertions_census_D07 import rollback_block

    # 1273 lane 5: the redemption takes the source-gate advisory lock inside the harness transaction and the census refuses a second
    # dispatch while it is held, so the redemption runs in its own block (rolled back, lock released) and the replay then runs
    # against the same claim marked consumed exactly as the redemption left it.
    with rollback_block():
        data = success(op, client, body)
        assert data["user"]["id"] == walk_in.pk
        claims = ClaimAccessToken(data["access"])
        assert (claims["surface"], claims["claim_membership_id"]) == ("member", membership.pk)
        issued.claim.refresh_from_db()
        assert issued.claim.consumed_at is not None
        transaction.set_rollback(True)
    type(issued.claim).objects.filter(pk=issued.claim.pk).update(consumed_at=timezone.now())
    with rollback_block():
        assert answer(send(client, op, body=body)) == (400, "invalid_claim_code")
        transaction.set_rollback(True)


def email_protocol(op, client, actor, sent):
    # 1290 sweep: cross the account-bound challenge lifecycle with the OTP actually captured by the fixture; backend/apps/accounts/views_registration.py:61-117 and services_registration.py:53-100
    from apps.accounts.models import EmailVerificationChallenge, PasswordResetEnvelope, User
    from apps.accounts.services_registration import issue_challenge

    name = op.bare_name
    if name == "auth-member-sign-up":
        email = f"d07-signup-{actor.pk}@example.test"
        success(op, client, {"email": email, "display_name": "Census applicant",
                             "password": "Census 1290 paper kite of steel!"})
        subject = User.objects.get(email=email)
        assert EmailVerificationChallenge.objects.filter(user=subject, consumed_at__isnull=True).exists()
        assert sent[-1][0] == email
    elif name == "auth-forgot-password":
        success(op, client, {"email": actor.email})
        envelope = PasswordResetEnvelope.objects.get(user=actor, email_normalized=actor.email)
        assert envelope.status == "pending" and not envelope.digest_is_live
    else:
        User.objects.filter(pk=actor.pk).update(email_verified_at=None)
        if name == "auth-email-verification-resend":
            success(op, client)
            assert EmailVerificationChallenge.objects.filter(user=actor, consumed_at__isnull=True).exists()
        else:
            challenge = issue_challenge(actor)
            success(op, client, {"code": sent[-1][1]})
            challenge.refresh_from_db()
            actor.refresh_from_db()
            assert challenge.consumed_at is not None and actor.email_verified_at is not None
        assert sent[-1][0] == actor.email


def phone_protocol(op, client, actor, transport, sent):
    # 1290 sweep: use an actual SMS challenge, delivery binding, or a verified number with another credential; backend/apps/accounts/views_phone.py:91-109,206-277 and services_phone_login.py:27-65
    from django.utils import timezone
    from apps.accounts.models_phone import PhoneVerificationChallenge
    from apps.accounts.services_phone import start_link
    from tests.accounts.test_phone_auth_p8 import NUMBER, code_from
    from tests.accounts.test_social_first_grant import issue_challenge

    name = op.bare_name
    body = {"phone": NUMBER}
    if name in {"auth-phone-login-start", "auth-phone-unlink"}:
        if name == "auth-phone-unlink":
            actor.set_password("Census phone backup password 1290!")
            actor.save(update_fields=["password"])
        actor.phone_e164 = NUMBER
        actor.save(update_fields=["phone_e164"])
        type(actor).objects.filter(pk=actor.pk).update(phone_verified_at=timezone.now())
    if name == "auth-phone-unlink":
        prove_identity(client, actor, "Census phone backup password 1290!")
        assert success(op, client) == {"phone_e164": "", "verified": False}
        actor.refresh_from_db()
        assert (actor.phone_e164, actor.phone_verified_at) == ("", None)
    elif name == "auth-phone-link-confirm":
        start_link(actor, NUMBER)
        data = success(op, client, {**body, "code": code_from(sent)})
        assert (data["phone_e164"], data["verified"]) == (NUMBER, True)
        assert PhoneVerificationChallenge.objects.get(user=actor, purpose="link").consumed_at is not None
    else:
        if name == "auth-phone-login-start" and transport == "native":
            body.update(delivery="device", client_platform="ios", challenge=issue_challenge(client))
        success(op, client, body)
        purpose = "login" if name == "auth-phone-login-start" else "link"
        row = PhoneVerificationChallenge.objects.get(user=actor, purpose=purpose)
        assert (row.phone_e164, row.consumed_at, sent[-1]["to"]) == (NUMBER, None, NUMBER)
        assert bool(row.attestation_challenge_id) == ("challenge" in body)


def device_protocol(op, client, actor, *, staff_space_id):
    # 1290 sweep: prove the first-grant challenge, WebAuthn options, and rotation on their actual credential transport; backend/apps/accounts/views_device.py:60-89,145-165 and views_device_passkey.py:63-85
    from apps.accounts.attestation import challenge_digest
    from apps.accounts.models_devices import DeviceAttestationChallenge, DeviceRefreshToken
    from apps.accounts.models_webauthn import WebAuthnCeremony
    from apps.accounts.services_device_tokens import issue_device_token_pair, token_fingerprint
    from rest_framework_simplejwt.tokens import AccessToken
    from tests.accounts.account_factories import device_grant
    from tests.accounts.test_native_passkeys_0120 import RP_ID
    from tests.accounts.test_social_first_grant import APP_ID, issue_challenge
    from tests.stage4.helpers import verified_staff

    name = op.bare_name
    identity = {"platform": "apple", "app_id": APP_ID, "environment": "development"}
    if name == "device-attestation-challenge":
        data = success(op, client, identity)
        row = DeviceAttestationChallenge.objects.get(challenge_digest=challenge_digest(data["challenge"]))
        assert (row.app_id, row.platform, row.consumed_at) == (APP_ID, "apple", None)
    elif name == "device-passkey-options":
        data = success(op, client, {**identity, "challenge": issue_challenge(client)})
        row = WebAuthnCeremony.objects.get(pk=data["ceremony"])
        assert (row.rp_id, row.challenge, row.consumed_at) == (RP_ID, data["options"]["challenge"], None)
    else:
        # 1290 sweep: rotate the roster actor's own MFA-backed staff or member grant; backend/apps/accounts/services_device_tokens.py:64-79,160-209
        verified_staff(actor)
        grant = device_grant(actor, staff_makerspace_id=staff_space_id)
        _access, refresh, family = issue_device_token_pair(actor, grant)
        data = success(op, client, {"refresh": refresh})
        assert str(data["device_grant"]["id"]) == str(grant.pk)
        assert (data["device_grant"]["authority"], data["device_grant"]["staff_makerspace_id"]) == (
            "staff" if staff_space_id else "member", staff_space_id)
        assert AccessToken(data["access"])["device_family_id"] == str(family.pk)
        assert data["refresh"] != refresh
        assert DeviceRefreshToken.objects.get(
            family=family, token_fingerprint=token_fingerprint(refresh)).rotated_at is not None


def assert_protocol(op, world, clients, settings, transport, refused_request):
    from django.db import transaction
    from rest_framework.test import APIClient
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.accounts.test_native_passkeys_0120 import phone
    from tests.census.adapters.d07_sweep_account_protocols import native_deployment
    from tests.census.assertions_census_D07 import rollback_block
    from tests.stage4.helpers import verified_staff

    name = op.bare_name
    with rollback_block(), deployment(name, settings) as sent:
        setup = native_deployment(settings, github=False) if name in DEVICE or (
            name == "auth-phone-login-start" and transport == "native") else nullcontext()
        with setup:
            for role in ROLE_CATALOG:
                with rollback_block():
                    sent.clear()
                    actor = world.actors[role.slug]
                    actor = type(actor).objects.get(pk=actor.pk)
                    caller = clients[role.slug]
                    no_credentials = APIClient(**({"HTTP_ORIGIN": "http://localhost:5000"} if transport == "browser" else {}))
                    if name in DEVICE and transport == "browser":
                        # 1290 sweep: require the browser-credential refusal for every role before parsing input; backend/apps/accounts/views_device.py:41-46,68-70,153-155 and views_device_passkey.py:78-80
                        probe = SimpleNamespace(operation=op, bindings={}, body={})
                        response = refused_request(caller, probe)
                        assert answer(response) == REFUSAL
                        assert response.data["detail"] == "Browser credential transport is not allowed on device auth routes."
                    elif name in DEVICE:
                        staff_space_id = world.home.pk if role.slug != "member" else None
                        device_protocol(op, no_credentials, actor, staff_space_id=staff_space_id)
                    elif name == "auth-claim-redeem":
                        claim_redemption(op, no_credentials, world, role.slug)
                    else:
                        if name in ATTACH and transport == "native":
                            # 1290 sweep: a selected tenant bearer is refused; exercise the account's real unselected member grant; backend/apps/accounts/authentication_device.py:66-79 and backend/apps/makerspaces/origin_scope.py:117-142
                            probe = SimpleNamespace(operation=op, bindings={}, body={})
                            assert answer(refused_request(caller, probe)) == REFUSAL
                            verified_staff(actor)
                            caller, _grant = phone(actor, platform="android")
                        elif name in PUBLIC:
                            caller = no_credentials
                        if name in PHONE:
                            phone_protocol(op, caller, actor, transport, sent)
                        else:
                            email_protocol(op, caller, actor, sent)
                    transaction.set_rollback(True)
        transaction.set_rollback(True)
