"""Round 24A shard 03 (decisions 627, 760, 898): stored deadlines and elapsed windows in accounts middleware, claims, PII access and attestation.

* ``ip_guard_middleware.LoginIPGuardMiddleware.process_view``  an auto-block refuses while ``blocked_until > now`` (strict) with a ``Retry-After`` of the elapsed seconds left
* ``claim_sessions.validated_claim_session``  a claim session is live while ``absolute_expires_at > now`` (strict)
* ``views_pii_access.PiiAccessView.delete``  a PII window can be closed while ``expires_at > now`` (strict), else 404
* ``attestation_play_integrity.verify_play_integrity``  the request timestamp may be at most ``DEVICE_ATTESTATION_CHALLENGE_TTL_SECONDS`` elapsed seconds from now (inclusive), either side
* ``attestation_app_attest_certificates.credential_certificate``  every chain certificate must satisfy ``not_before <= now <= not_after`` (inclusive)
"""
import base64
import hashlib
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
from django.conf import settings
from django.http import Http404

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_r22a_world_census_D04 import EDGE, freeze
from tests.census.scenarios_census_D04 import key


def ip_block(invoke, case, patch):
    from apps.accounts import ip_guard_middleware as module
    from apps.accounts.models_ip_access import IPAutoBlock
    end = case.bounds[1]
    patch.setattr(module, "guarded", lambda view, route: True)
    patch.setattr(module.ip_guard, "device_bypasses_auto_block", lambda request: False)
    patch.setattr(module.ip_rules, "decision", lambda address: (None, None))
    for at, blocked in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        source = NS(address="203.0.113.7", key="k" + uuid4().hex[:20])
        patch.setattr(module.ip_guard, "client_source", lambda request: source)
        IPAutoBlock.objects.create(ip_key=source.key, network="203.0.113.7", blocked_until=end)
        freeze(patch, at)
        request = NS(method="POST", resolver_match=NS(view_name="census-login"))
        response = invoke(module.LoginIPGuardMiddleware(lambda r: None), request, lambda r: None, (), {})
        if blocked:
            assert response.status_code == 429 and response["Retry-After"] == "1", (case.name, at)  # max(1, elapsed seconds left)
        else:
            assert response is None, (case.name, at)  # blocked_until > now is strict


def claim_session(invoke, case, patch):
    from apps.accounts.claim_sessions import ClaimSessionInvalid
    from apps.accounts.models import MemberClaimCode
    from apps.makerspaces.models import MakerspaceMembership
    start, end = case.bounds
    for at, live in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        world = mk_world(case)
        user = world.member
        user.is_walk_in = True
        user.set_unusable_password()
        user.save()
        user.refresh_from_db()
        membership = MakerspaceMembership.objects.get(user=user, makerspace=world.space)
        session = uuid4()
        fill(MemberClaimCode, world.ctx, membership=membership, session_id=session, consumed_at=start, absolute_expires_at=end, issued_by=world.actor)
        token = {"kind": "person", "claim_session_id": str(session), "credential_generation": user.credential_generation, "claim_membership_id": membership.pk,
                 "claim_makerspace_id": world.space.pk, "user_id": user.pk, "absolute_expires_at": int(end.timestamp())}
        freeze(patch, at)
        if live:
            assert invoke(token).session_id == session, (case.name, at)
        else:
            with pytest.raises(ClaimSessionInvalid):
                invoke(token)


def pii_delete(invoke, case, patch):
    from apps.accounts import views_pii_access as module
    from apps.accounts.models_pii_access import PlatformPiiAccessGrant
    closed = []
    end = case.bounds[1]
    for at, live in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        world = mk_world(case)
        patch.setattr(module, "_space", lambda request, makerspace_id, superadmin_only: world.space)
        patch.setattr(module, "_status", lambda request, space: "status")
        patch.setattr(module.pii_access, "close_grant", lambda actor, grant: closed.append(grant.pk))
        grant = fill(PlatformPiiAccessGrant, world.ctx, actor=world.actor, makerspace=world.space, expires_at=end, opened_at=case.bounds[0] - timedelta(days=1), reason="census window proof")
        freeze(patch, at)
        request = NS(user=world.actor)
        if live:
            assert invoke(module.PiiAccessView(), request, world.space.pk) == "status" and closed[-1] == grant.pk, (case.name, at)
        else:
            with pytest.raises(Http404):
                invoke(module.PiiAccessView(), request, world.space.pk)
            assert grant.pk not in closed, (case.name, at)


def play_integrity(invoke, case, patch):
    from apps.accounts import attestation_play_integrity as module
    from apps.accounts.attestation import AttestationRejected
    digest, raw, end = "ab" * 32, "raw-challenge", case.bounds[1]
    ttl = settings.DEVICE_ATTESTATION_CHALLENGE_TTL_SECONDS
    challenge = NS(app_id="app.example", signing_identity=digest, signing_identities=[digest], environment="development")
    request_hash = base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()).rstrip(b"=").decode()
    freeze(patch, end)
    for millis, accepted in ((-ttl * 1000, True), (-ttl * 1000 - 1, False), (ttl * 1000, True), (ttl * 1000 + 1, False)):
        stamp_ms = int(end.timestamp() * 1000) + millis
        patch.setattr(module, "_decode", lambda app_id, token, stamp_ms=stamp_ms: {"tokenPayloadExternal": {
            "requestDetails": {"requestHash": request_hash, "requestPackageName": "app.example", "timestampMillis": str(stamp_ms)},
            "appIntegrity": {"certificateSha256Digest": [digest]}, "deviceIntegrity": {"deviceRecognitionVerdict": ["MEETS_DEVICE_INTEGRITY"]}}})
        if accepted:
            assert invoke(challenge, raw, {"type": "play_integrity", "token": "t"}).subject == f"app.example:{digest}", (case.name, millis)
        else:
            with pytest.raises(AttestationRejected):
                invoke(challenge, raw, {"type": "play_integrity", "token": "t"})


def _certificate(valid_to, name):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    private = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(private.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(valid_to - timedelta(days=30)).not_valid_after(valid_to).sign(private, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


def app_attest_certificate(invoke, case, patch):
    end = case.bounds[1]
    chain = [_certificate(end, "leaf"), _certificate(end, "intermediate")]
    for at, inside in ((end - EDGE, True), (end, True), (end + EDGE, False)):
        freeze(patch, at)
        with pytest.raises(Exception) as error:  # the generated chain is not signed by Apple: only the validity verdict is observable
            invoke(chain)
        assert (str(error.value) == "Certificate outside validity period") is not inside, (case.name, at, error.value)  # not_after is inclusive


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("accounts.ip_guard_middleware", "LoginIPGuardMiddleware.process_view", ip_block),
    _case("accounts.claim_sessions", "validated_claim_session", claim_session),
    _case("accounts.views_pii_access", "PiiAccessView.delete", pii_delete),
    _case("accounts.attestation_play_integrity", "verify_play_integrity", play_integrity),
    _case("accounts.attestation_app_attest_certificates", "credential_certificate", app_attest_certificate),
))
DATABASE_CASES = set(CASES) - {key("accounts.attestation_play_integrity", "verify_play_integrity"), key("accounts.attestation_app_attest_certificates", "credential_certificate")}
