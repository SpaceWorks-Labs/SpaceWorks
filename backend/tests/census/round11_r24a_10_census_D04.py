"""Round 24A shard 10 (decisions 627, 760, 898): WhatsApp media grants (a real ``PaymentDocument`` (a bill of a pending charge) world).

A grant lives for ``expires_at`` and is spent from that instant: every rule compares stored instants, never a calendar day.

* ``notification_media.media_source_targets``  a token resolves to its tenants while ``expires_at > now`` (strict), else the empty set
* ``notification_media.consume_grant``         a token reaches the source discovery only while ``expires_at > now`` (strict)
* ``notification_media._consume_locked_sources``  the locked consume (and the post-render re-read) honour a grant only while ``expires_at > now`` (strict) and stamp ``consumed_at = now``
* ``notification_media.cleanup_grants``        a grant is swept once ``expires_at <= now`` (INCLUSIVE) and an unexpired unconsumed one is kept
"""
import secrets
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

from django.utils import timezone

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def grant_world(case, *, expires_at, consumed_at=None):
    """``(world, grant, token)``: a persisted receipt document of a payment, a delivery of the space and a media grant on them."""
    from apps.integrations.models_contract import NotificationDelivery
    from apps.integrations.models_notification_media import NotificationMediaGrant
    from apps.integrations.notification_media import digest
    from apps.payments.models import Payment
    from apps.payments.models_documents import PaymentDocument
    world = mk_world(case)
    payment = fill(Payment, world.ctx, makerspace=world.space, member=world.member, currency="usd", amount=Decimal("5"), status="pending")
    document = fill(PaymentDocument, world.ctx, makerspace=world.space, payment=payment, sequence=1, number="B-" + uuid4().hex[:10], kind="bill", issuer={"name": "Census"},
                    payer_label="Payer", payer_type="member", amount=Decimal("5"), currency="usd", money_at=timezone.now(),
                    lines=[{"label": "Fee", "quantity": "1", "unit_amount": "5", "total": "5"}])
    delivery = fill(NotificationDelivery, world.ctx, makerspace=world.space)
    token = secrets.token_urlsafe(32)
    grant = fill(NotificationMediaGrant, world.ctx, delivery=delivery, document=document, storage_makerspace=world.space, token_digest=digest(token), expires_at=expires_at,
                 consumed_at=consumed_at)
    return world, grant, token


def source_targets(invoke, case, patch):
    end = case.bounds[1]
    for at, live in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        world, _grant, token = grant_world(case, expires_at=end)
        freeze(patch, at)
        assert invoke(token) == ({world.space.pk} if live else set()), (case.name, at)


def consume(invoke, case, patch):
    from apps.integrations import notification_media as module
    end = case.bounds[1]
    seen = []

    def discover(delivery):
        seen.append(delivery.pk)
        raise module.DocumentDeliveryError("document_not_authorized")  # stop after the expiry gate: only reaching it is observed
    patch.setattr(module, "_discover", discover)
    for at, live in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        _world, grant, token = grant_world(case, expires_at=end)
        seen.clear()
        freeze(patch, at)
        assert invoke(token) is None
        assert bool(seen) is live, (case.name, at)  # strict: the instant itself is already spent


def consume_locked(invoke, case, patch):
    from apps.integrations import notification_media as module
    end = case.bounds[1]
    reference = NS(document_id=1, revision="")
    scopes = set()  # the source space is the delivery's own
    patch.setattr(module, "live_delivery", lambda delivery: True)
    patch.setattr(module, "_discover", lambda delivery: (reference, scopes))
    patch.setattr(module, "media_source_for", lambda ref: NS(media_field="document"))
    patch.setattr(module, "_matches", lambda grant, ref: True)
    patch.setattr(module, "authorized_attachment", lambda *a, **k: None)
    patch.setattr(module, "render_attachment", lambda *a, **k: ("receipt.pdf", b"%PDF", None))
    patch.setattr(module, "attachment_references", lambda envelope: [reference])
    for at, live in ((end - EDGE, True), (end, False)):
        world, grant, _token = grant_world(case, expires_at=end)
        freeze(patch, at)
        scopes.clear()
        scopes.add(world.space.pk)
        result = invoke(grant, reference, scopes, world.space.pk)
        stored = type(grant).objects.get(pk=grant.pk).consumed_at
        assert (result == ("receipt.pdf", b"%PDF")) is live and (stored == at if live else stored is None), (case.name, at)  # strict expiry; consume stamps the clock


def cleanup(invoke, case, patch):
    from apps.integrations.models_notification_media import NotificationMediaGrant
    end = case.bounds[1]
    for at, swept in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        _world, grant, _token = grant_world(case, expires_at=end)
        freeze(patch, at)
        invoke(limit=50)
        assert NotificationMediaGrant.objects.filter(pk=grant.pk).exists() is not swept, (case.name, at)  # expires_at <= now is swept


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("integrations.notification_media", "media_source_targets", source_targets),
    _case("integrations.notification_media", "consume_grant", consume),
    _case("integrations.notification_media", "_consume_locked_sources", consume_locked),
    _case("integrations.notification_media", "cleanup_grants", cleanup),
))
DATABASE_CASES = set(CASES)
