"""Round 32 lane D shard 03 (decisions 627, 760, 1016): wallet passes and the cutout task, real function bodies.

* ``wallet.apple.pass_json``                      an expired pass without its own ``expires_at`` shows ``expirationDate`` = the call instant (UTC second); a valid one and an explicit one never read the clock
* ``wallet.credential_parsing.parse_apple``       a generated certificate whose ``notAfter`` is the scenario midnight is valid only STRICTLY before it (``expires <= now`` refuses)
* ``wallet.credential_service._group``            ``expires_soon`` is ``expires_at <= now + EXPIRY_WARNING_DAYS`` (elapsed days, inclusive)
* ``wallet.credentials._apple_from_row``          a certificate with ``expires_at <= now`` cannot sign (None), one microsecond earlier it can
* ``wallet.views_apple.ApplePassSerialsView.get`` (persisted) ``passesUpdatedSince`` is strict (``last_updated_at > since``) and ``lastUpdated`` is the call instant's whole epoch second
* ``tasks.process_photo_cutout``                  (no database) the task reads no clock; a backoff answer re-raises as a retry with that countdown, no answer returns the id
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key


def pass_json(case, patch):
    import json
    from apps.card_designs.wallet.apple import pass_json as build
    creds = NS(pass_type_id="pass.r32d", team_id="TEAM123456")
    base = {"qr": "", "standing": "expired", "issuer": "R32D", "name": "Ada", "number": "1", "valid_until": "2030", "label": "Member", "label_value": "x"}
    for at in edges(case):
        freeze(patch, at)
        body = json.loads(build(creds, "serial-1", dict(base)))
        assert body["expirationDate"] == at.astimezone(dt_timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") and "voided" not in body, (case.name, at)
        explicit = json.loads(build(creds, "serial-1", {**base, "expires_at": "2030-01-01T00:00:00Z"}))
        assert explicit["expirationDate"] == "2030-01-01T00:00:00Z"
        assert "expirationDate" not in json.loads(build(creds, "serial-1", {**base, "standing": "valid"}))


def _certificate(not_after):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    ca_key, key_ = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))

    def name(common, extra=None):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common), *[x509.NameAttribute(oid, value) for oid, value in (extra or {}).items()]])

    def cert(subject, issuer, public, signer, *, ca=False):
        return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(public).serial_number(x509.random_serial_number())
                .not_valid_before(not_after - timedelta(days=30)).not_valid_after(not_after)
                .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True).sign(signer, hashes.SHA256()))
    ca_name = name("R32D WWDR CA")
    ca = cert(ca_name, ca_name, ca_key.public_key(), ca_key, ca=True)
    leaf = cert(name("Pass Type ID: pass.r32d", {NameOID.USER_ID: "pass.r32d", NameOID.ORGANIZATIONAL_UNIT_NAME: "TEAM123456"}), ca_name, key_.public_key(), ca_key)
    pem = lambda c: c.public_bytes(serialization.Encoding.PEM).decode()
    private = key_.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return {"apple_pass_type_id": "pass.r32d", "apple_team_id": "TEAM123456", "apple_cert_pem": pem(leaf), "apple_key_pem": private, "apple_wwdr_pem": pem(ca)}


def parse_apple(case, patch):
    from rest_framework.exceptions import ValidationError
    from apps.card_designs.wallet import credential_parsing as parsing
    end = case.bounds[1]
    data = _certificate(end)
    freeze(patch, end - EDGE)
    parsed = parsing.parse_apple(data, {})
    assert parsed["expires_at"] == end and len(parsed["fingerprint"]) == 64, case.name
    for at in (end, end + EDGE):
        freeze(patch, at)
        with pytest.raises(ValidationError) as caught:
            parsing.parse_apple(data, {})
        assert "apple_cert_pem" in caught.value.detail, (case.name, at)


def group(case, patch):
    from apps.card_designs.wallet.credential_parsing import EXPIRY_WARNING_DAYS
    assert EXPIRY_WARNING_DAYS == 30  # the length itself: a changed number fails
    from apps.card_designs.wallet import credential_parsing as parsing
    from apps.card_designs.wallet.credential_service import _group
    days = timedelta(days=parsing.EXPIRY_WARNING_DAYS)
    at = case.bounds[1]
    freeze(patch, at)

    def row(expires):
        return NS(apple_cert_expires_at=expires, apple_complete=True, apple_pass_type_id="p", apple_team_id="t", apple_cert_fingerprint="f")
    for expires, soon in ((at + days - EDGE, True), (at + days, True), (at + days + EDGE, False)):
        assert _group(row(expires), "apple")["expires_soon"] is soon, (case.name, expires)
    assert _group(NS(**{**vars(row(at)), "apple_complete": False}), "apple")["expires_soon"] is False and _group(None, "apple") == {"configured": False}


def apple_from_row(case, patch):
    from apps.card_designs.wallet import credentials
    end = case.bounds[1]

    def row(expires):
        return NS(apple_complete=True, apple_cert_expires_at=expires, apple_pass_type_id="pass.r32d", apple_team_id="TEAM123456", secret=lambda name: "pem-" + name)
    for at, usable in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        got = credentials._apple_from_row(row(end), "platform")
        assert (got is not None) is usable, (case.name, at)
    assert credentials._apple_from_row(row(None), "platform") is not None, case.name


def serials(case, patch):
    from rest_framework.test import APIRequestFactory
    from apps.card_designs.models import WalletDeviceRegistration, WalletPass
    from apps.card_designs.wallet.credentials import auth_token, digest
    from apps.card_designs.wallet.views_apple import ApplePassSerialsView
    from apps.makerspaces import member_card_services as cards
    from tests.l3_local.helpers import card_space, manager, member
    from uuid import uuid4
    slug = "r32d-" + uuid4().hex[:10]
    space = card_space(slug, features=("membership.wallet_passes",))
    card = cards.issue_card(manager(space), member(space)[1])
    stamped = case.bounds[1]
    row = WalletPass.objects.create(makerspace=space, member_card=card, platform="apple", serial=slug, auth_token_digest=digest(auth_token(slug)), content_digest="x", pass_type_id="pass.r32d")
    WalletPass.objects.filter(pk=row.pk).update(last_updated_at=stamped)
    WalletDeviceRegistration.objects.create(wallet_pass=row, device_digest=digest("device-r32d"))
    view = ApplePassSerialsView.as_view()

    def call(since, at):
        freeze(patch, at)
        return view(APIRequestFactory().get("/", {"passesUpdatedSince": str(since)} if since is not None else {}), device="device-r32d", pass_type="pass.r32d")
    epoch = int(stamped.timestamp())
    assert call(None, stamped).status_code == 200
    assert call(epoch, stamped).status_code == 204, (case.name, "strictly after since")
    answer = call(epoch - 1, stamped + EDGE)
    assert answer.status_code == 200 and answer.data["serialNumbers"] == [slug] and answer.data["lastUpdated"] == str(epoch), case.name
    assert call(epoch - 1, stamped - EDGE).data["lastUpdated"] == str(epoch - 1), case.name


def cutout_task(case, patch):
    from celery.exceptions import Retry, SoftTimeLimitExceeded
    from django.utils import timezone
    from apps.card_designs import cutouts, tasks
    clock, retries = [], []
    patch.setattr(timezone, "now", lambda: clock.append(1) or case.now)
    patch.setattr(tasks.process_photo_cutout, "retry", lambda **kwargs: retries.append(kwargs) or Retry("again"))
    patch.setattr(cutouts, "run", lambda cutout_id: 30 if cutout_id == 1 else None)
    patch.setattr(cutouts, "timed_out", lambda cutout_id: 600)
    assert tasks.process_photo_cutout.run(2) == 2 and retries == []
    with pytest.raises(Retry):
        tasks.process_photo_cutout.run(1)

    def interrupted(cutout_id):
        raise SoftTimeLimitExceeded()
    patch.setattr(cutouts, "run", interrupted)
    with pytest.raises(Retry):
        tasks.process_photo_cutout.run(3)
    assert retries == [{"countdown": 30}, {"countdown": 600}] and clock == [], case.name


_W = "card_designs.wallet."
CASES = {
    key(_W + "apple", "pass_json"): pass_json,
    key(_W + "credential_parsing", "parse_apple"): parse_apple,
    key(_W + "credential_service", "_group"): group,
    key(_W + "credentials", "_apple_from_row"): apple_from_row,
    key(_W + "views_apple", "ApplePassSerialsView.get"): serials,
    key("card_designs.tasks", "process_photo_cutout"): cutout_task,
}
DATABASE_CASES = {key(_W + "views_apple", "ApplePassSerialsView.get")}
