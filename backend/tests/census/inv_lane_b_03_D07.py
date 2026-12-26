"""D07 inventory lane B, third shard: request-body facts that need real state (an email challenge, a Firebase project, a push
subscription). Imports are lazy and every function returns at once for an operation outside its route, so loading this shard cannot
affect another lane."""


def _name(operation):
    return operation.bare_name.split(":")[-1]


def _issue_code(world, email):
    """A REAL email challenge from `contact_verification.issue_code`; only the random code is fixed while it is generated."""
    from unittest.mock import patch
    from apps.hardware_requests import contact_verification as verification
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    with boundary_tenant_write(world.space.pk), patch.object(verification, "_generate_otp", return_value="482913"):
        verification.issue_code(world.space, email)


def issue_report_facts(operation, world):
    """`public-issue-report` proves the address first: a guest booking of that address (the report's subject) and a REAL email
    challenge issued by `contact_verification.issue_code` (its random code replaced by a fixed one only while it is generated)."""
    if _name(operation) == "public-issue-photo-upload":  # the address is proven before a photo reserves storage
        email = "d07b-guest@example.test"
        _issue_code(world, email)
        return {"contact_email": email, "email_code": "482913"}
    if _name(operation) != "public-issue-report":
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.bookings.models import BookableSpace, Booking
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    room = local_row(BookableSpace, world)
    email, start = "d07b-guest@example.test", timezone.now() - timedelta(hours=3)
    with boundary_tenant_write(world.space.pk):
        booking = Booking.objects.filter(space=room, email=email).first() or Booking.objects.create(
            space=room, member=None, name="D07 guest", email=email, starts_at=start, ends_at=start + timedelta(hours=1),
            status="confirmed")
    _issue_code(world, email)
    return {"contact_name": "D07 guest", "contact_email": email, "email_code": "482913", "booking_id": booking.pk,
            "title": "D07 lane B report", "description": "D07 lane B report body"}


FIREBASE_PROJECT = "d07-lane-b-project"
FIREBASE_SENT = []  # the challenges the outbound FCM double "sent" (no network)


def firebase_web_config():
    """Public web identifiers (a published NIST P-256 point as the VAPID public key): dummies, not credentials."""
    import base64
    point = bytes.fromhex("04" "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"
                          "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5")
    return {"api_key": "AIzaD07LaneB", "auth_domain": "d07-lane-b.firebaseapp.com", "project_id": FIREBASE_PROJECT,
            "app_id": "1:123:web:d07", "messaging_sender_id": "123", "measurement_id": "",
            "vapid_public_key": base64.urlsafe_b64encode(point).decode().rstrip("=")}


_SERVICE_ACCOUNT = []


def service_account_json():
    """A throw-away service-account document (freshly generated RSA key, dummy e-mail): never a real credential."""
    if not _SERVICE_ACCOUNT:
        import json
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        _SERVICE_ACCOUNT.append(json.dumps({"project_id": FIREBASE_PROJECT, "client_email": "d07@example.test",
                                            "private_key": pem, "token_uri": "https://oauth.example"}))
    return _SERVICE_ACCOUNT[0]


def firebase_send_double(push_settings, project, fid, challenge, nonce):
    """Stands in for `push_firebase_browser.send_challenge`: records the challenge, makes no network call."""
    FIREBASE_SENT.append((project, fid, challenge, nonce))


def firebase_facts(operation, world):
    """Begin and unsubscribe name the configured project and an installation id; begin also a challenge id. Confirm names a challenge
    the REAL store holds: `begin` (the production proof) is run for the world's actor and space with a fresh installation id, its
    outbound FCM send is the fixture's double (which records the nonce and, unlike the real `send`, leaves the cache alone)."""
    if _name(operation) == "browser-firebase-confirm":
        import uuid
        from apps.integrations.models_push import PlatformPushSettings
        from apps.notifications import browser_firebase_challenge as proof
        fid, challenge = "d07laneBconfirm" + uuid.uuid4().hex[:12], str(uuid.uuid4())
        proof.begin(actor=world.actor, space=world.space, project=FIREBASE_PROJECT, fid=fid, challenge=challenge,
                    push_settings=PlatformPushSettings.objects.first())
        _project, _fid, _challenge, nonce = FIREBASE_SENT[-1]
        assert (_fid, _challenge) == (fid, challenge)
        return {"project_id": FIREBASE_PROJECT, "fid": fid, "challenge": challenge, "nonce": nonce}
    if _name(operation) != "browser-firebase-challenge":
        return {}
    import uuid
    facts = {"project_id": FIREBASE_PROJECT, "fid": "d07laneBinstallation01"}
    if operation.method == "POST":
        facts["challenge_id"] = str(uuid.uuid4())
    return facts


def push_facts(operation, world):
    """A browser push subscription of a supported push service: https endpoint, a P-256 `p256dh` point and a 16-byte `auth`."""
    if _name(operation) != "browser-alert-subscriptions" or operation.method != "POST":
        return {}
    import base64
    point = bytes.fromhex("04" "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"
                          "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5")
    return {"endpoint": "https://fcm.googleapis.com/fcm/send/d07-lane-b-endpoint",
            "keys": {"p256dh": base64.urlsafe_b64encode(point).decode().rstrip("="),
                     "auth": base64.urlsafe_b64encode(b"d07laneBauth0001").decode().rstrip("=")}}
