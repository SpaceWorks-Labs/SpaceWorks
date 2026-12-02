"""Lane C inventory shard, part 11 (CEN-CD): the last state builders of lane C.

Importing never touches the database; every row is made by the writer production uses where one exists.

* `payment-reconciliation-refund`: the SHARED builder (`d07_builders_r14a.online_payment`) settles one capture id (`pi_d07`) for every
  space, and a provider charge id is unique across tenants, so the AWAY space's build collided. FACTS run before BUILDERS, so the same
  loan and payment are settled here first with a capture id per space; the shared builder then finds a settled payment and leaves it.
* `capture-flag-resolve`: the sampler picks `issue_received`, which a flag that cannot be receipted refuses (`document_held`,
  capture_flags.py:129); `acknowledged` with a note is the other resolution the writer admits for every flag.
* `delivery-log-retry`: a FAILED `NotificationDeliveryLog` of the space (`kind=channel`), retried at its current generation.
* `member-saved-resume-*`: saved details switched on with the local account key broker (`environment`), and a resume asset of the
  actor made by `assets.create_resume` (the storage presign is the only double). The keyed commands also need an `Idempotency-Key`
  header the shared sender does not set; that part is a harness need (see the report).
* `contract-endpoint-start` / `-verify`: a WhatsApp (Twilio) channel configuration with its own credentials; the start needs no
  provider I/O, and the verify route's idempotent branch (a challenge already consumed by its verified endpoint) needs none either.
"""
import hashlib
from uuid import uuid4

SAVED_RESUME_ROUTES = frozenset({"member-saved-resume-create", "member-saved-resume-detail", "member-saved-resume-complete",
                                 "member-saved-resume-download"})
PERSONAL_ROUTES = frozenset({"contract-endpoint-start", "contract-endpoint-verify"})
MARK = "d07-lane-c11"


def _admitted(world):
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    return boundary_tenant_write(world.space.pk)


def environment(operation, settings, monkeypatch):
    """A refund-provider double for the reconciliation refund (the request is asserted, never the PSP), else: saved details on, with a throw-away local account key (the same switches `tests/accounts/saved_details/conftest.py` sets)."""
    if operation.bare_name == "payment-reconciliation-refund":
        from types import SimpleNamespace
        from apps.payments.providers.base import RefundResult
        monkeypatch.setattr("apps.payments.services_refunds.source_for_payment", lambda payment: SimpleNamespace(secret="sk_test_d07"))
        monkeypatch.setattr("apps.payments.services_refunds.get_provider", lambda _provider: SimpleNamespace(
            create_refund=lambda source, request: RefundResult(refund_id="re_d07_" + request.reference, status="succeeded")))
    if operation.bare_name in SAVED_RESUME_ROUTES:
        from cryptography.fernet import Fernet
        from apps.accounts.saved_details import fields
        from tests.accounts.saved_details.conftest import ContractFields
        for name, value in (("ACCOUNT_SAVED_DETAILS_ENABLED", True), ("ACCOUNT_PII_KEY_BROKER", "local"),
                            ("ACCOUNT_PII_MASTER_KEY", Fernet.generate_key().decode()), ("ACCOUNT_PII_MASTER_KEY_PREVIOUS", ""),
                            ("PII_ENCRYPTION_ENABLED", False)):
            setattr(settings, name, value)  # the pytest-django fixture restores it (monkeypatch + raising=False would DELETE a default on undo)
        monkeypatch.setattr(fields, "_provider", ContractFields())


def online_refund_state(operation, world):
    """A loan-deposit charge captured online with a capture id of THIS space (see the module docstring)."""
    if operation.bare_name != "payment-reconciliation-refund":
        return {}
    from decimal import Decimal
    from unittest.mock import patch
    from django.db import transaction
    from apps.hardware_requests.models import HardwareRequest
    from apps.payments import services as payment_services
    from apps.payments.models import Payment
    from apps.payments.online_settlement import settle_capture
    from apps.payments.resolution import PaymentSource
    from tests.census.adapters.d07_builders_r14a import MARKER
    tag = MARKER + "-online"
    with _admitted(world):
        loan = HardwareRequest.objects.filter(makerspace=world.space, requester_username=tag).first()
        if loan is None:
            loan = HardwareRequest.objects.create(makerspace=world.space, requester=world.actor, requester_username=tag,
                                                  status=HardwareRequest.Status.RETURNED)
        payment = Payment.objects.filter(makerspace=world.space, subject_type="loan_deposit", subject_id=loan.pk).first()
        if payment is None:
            source = PaymentSource("raw", "sk_test_d07", "whsec_d07", publishable_key="pk_test_d07")
            with patch("apps.payments.availability.online_payments_enabled", return_value=True), \
                    patch("apps.payments.services.resolve_payment_source", return_value=source):
                payment = payment_services.create_payment(
                    makerspace=world.space, subject_type="loan_deposit", subject_id=loan.pk, member=world.actor,
                    amount=Decimal("100.00"), currency="usd", created_by=world.actor)
        if payment.status == Payment.Status.PENDING:
            with transaction.atomic():
                locked = Payment.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=payment.pk)
                settle_capture(locked, provider=Payment.Provider.STRIPE, capture_id=f"pi_d07_s{world.space.pk}",
                               event_id=f"evt_d07_s{world.space.pk}", minor=10000, currency="usd")
    return {}


def capture_flag_facts(operation, world):
    if operation.bare_name == "capture-flag-resolve":
        return {"resolution": "acknowledged", "note": "d07 census: reviewed by the operator"}
    return {}


def delivery_log(operation, world):
    """A failed channel delivery of the space (`retry_delivery` only re-queues a FAILED row)."""
    if operation.bare_name != "delivery-log-retry":
        return {}
    from apps.integrations.models_notifications import NotificationDeliveryLog
    with _admitted(world):
        row = NotificationDeliveryLog.objects.filter(makerspace=world.space, event=MARK).first()
        if row is None:
            row = NotificationDeliveryLog.objects.create(makerspace=world.space, channel="native_push", feature="hardware_requests",
                                                         event=MARK, text_body="d07", status="failed", error="d07")
    return {"kind": "channel", "pk": row.pk}


def delivery_log_facts(operation, world):
    return {"generation": 0} if operation.bare_name == "delivery-log-retry" else {}


def _asset(world, *, state):
    """The actor's resume made by `assets.create_resume` (presign double), then moved to the state the route reads."""
    from datetime import timedelta
    from unittest.mock import patch
    from django.utils import timezone
    from apps.accounts.saved_details import assets, storage
    from apps.accounts.saved_details.models import MemberSavedAsset
    from apps.makerspaces.private_upload_transport import UploadDescriptor
    key = f"d07-saved-asset-{state}"
    found = world.objects.get(key)
    if found is not None:
        return found
    with patch.object(storage, "initialize", lambda asset: UploadDescriptor(
            method="POST", url="https://storage.example/upload", fields={"key": asset.staging_key},
            expires_at=timezone.now() + timedelta(minutes=10), generation=asset.generation)):
        created = assets.create_resume(world.actor.pk, {"filename": "resume.pdf", "mime": "application/pdf", "bytes": 10}, uuid4())
    if state != "uploading":
        MemberSavedAsset.objects.filter(pk=created["asset_id"]).update(state=state)
    world.objects[key] = MemberSavedAsset.objects.get(pk=created["asset_id"])
    return world.objects[key]


def saved_resume(operation, world):
    if operation.bare_name not in SAVED_RESUME_ROUTES - {"member-saved-resume-create"}:
        return {}
    ready = operation.bare_name == "member-saved-resume-download"
    return {"asset_id": _asset(world, state="ready" if ready else "uploading").pk}


def saved_resume_facts(operation, world):
    if operation.bare_name == "member-saved-resume-complete":
        asset = _asset(world, state="uploading")
        return {"operation_id": str(uuid4()), "expected_version": asset.version, "generation": asset.generation}
    if operation.bare_name == "member-saved-resume-create":
        return {"operation_id": str(uuid4()), "filename": "resume.pdf", "mime": "application/pdf", "bytes": 10}
    return {}


def whatsapp_config(world):
    """The space's WhatsApp channel on Twilio with its own credentials (enabled, personal-enabled, named installation)."""
    from tests.census.inv_lane_c_08_D07 import _config
    tag = hashlib.md5(f"{MARK}-{world.space.pk}".encode()).hexdigest()
    creds = {"account_sid": "AC" + tag, "auth_token": "w" * 24 + tag[:8], "whatsapp_sender": f"+1415557{world.space.pk % 10000:04d}",
             "public_base_url": "https://api.example.test"}
    return _config(world.space, "whatsapp", "twilio", creds, "wa-business-" + tag[:8])


def personal_proof(operation, world):
    if operation.bare_name not in PERSONAL_ROUTES:
        return {}
    from datetime import timedelta
    from django.utils import timezone
    from apps.integrations.models_endpoints import NotificationEndpoint, NotificationEndpointChallenge
    config = whatsapp_config(world)
    if operation.bare_name == "contract-endpoint-start":
        return {}
    with _admitted(world):
        now = timezone.now()
        endpoint = NotificationEndpoint.objects.filter(makerspace=world.space, user=world.actor, configuration=config).first()
        if endpoint is None:
            endpoint = NotificationEndpoint.objects.create(
                makerspace=world.space, user=world.actor, configuration=config, channel="whatsapp", provider="twilio",
                destination="+14155550123", provider_subject="+14155550123", identity_digest=hashlib.sha256(MARK.encode()).hexdigest(),
                integration_identity=config.integration_identity, integration_generation=config.generation,
                verified_at=now - timedelta(hours=1), consented_at=now - timedelta(hours=1), consent_version="v1")
        challenge = NotificationEndpointChallenge.objects.filter(makerspace=world.space, user=world.actor, endpoint=endpoint).first()
        if challenge is None:
            challenge = NotificationEndpointChallenge.objects.create(
                makerspace=world.space, user=world.actor, configuration=config, integration_generation=config.generation,
                integration_identity=config.integration_identity, endpoint=endpoint, code_digest=uuid4().hex * 2,
                expires_at=now + timedelta(minutes=10), consumed_at=now, consented_at=now, consent_version="v1")
    return {"challenge_id": challenge.pk}


def personal_proof_facts(operation, world):
    if operation.bare_name == "contract-endpoint-start":
        return {"channel": "whatsapp", "consent": True, "consent_version": "v1"}
    return {}


BUILDERS = (delivery_log, saved_resume, personal_proof)
FACTS = (online_refund_state, capture_flag_facts, delivery_log_facts, saved_resume_facts, personal_proof_facts)
