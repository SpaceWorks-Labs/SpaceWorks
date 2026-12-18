"""Replay equality for presign-issuing creates (reviewed convention: presign URLs are transient).

``receipt_commands.create_claim_upload`` and ``file_commands.create`` deliberately re-sign on every
replay while the upload is ``initiated`` (the receipt never stores a bearer credential). So a replay
must equal the first response EXACTLY except the signature-bearing parts of ``upload``; those must
still target the identical bucket URL and staging key, carry the identical policy conditions, and
expire in the future. Responses without an ``upload`` descriptor compare exactly.
"""
import base64
import json

from django.utils import timezone
from django.utils.dateparse import parse_datetime

SIGNED = {"policy", "x-amz-signature", "x-amz-date", "x-amz-credential", "x-amz-security-token", "signature", "awsaccesskeyid"}
SIGNED_CONDITIONS = {"x-amz-date", "x-amz-credential"}


def _conditions(policy):
    body = json.loads(base64.b64decode(policy))
    kept = [c for c in body["conditions"] if not (isinstance(c, dict) and SIGNED_CONDITIONS & {k.lower() for k in c})]
    return sorted(json.dumps(c, sort_keys=True) for c in kept)


def _stable(fields):
    return {k: v for k, v in fields.items() if k.lower() not in SIGNED}


def assert_same_replay(first, replay):
    from tests.census.adapters.d02_keyed_payout import is_batch_summary
    if is_batch_summary(first, replay):  # export.create: stored batch identity, optional preview (documented)
        return
    batch = {"id", "event_id", "state", "total", "completed", "failures", "allowed_actions"}
    if isinstance(first, dict) and batch <= first.keys() and isinstance(replay, dict) and batch <= replay.keys():
        # CertificateIssueBatch.project reads the LIVE row: the same batch, its worker may have advanced it since the first
        # answer (queued -> running -> completed), so identity and size are exact and progress is monotone.
        rank = {"queued": 0, "running": 1, "completed": 2, "failed": 2}
        assert (replay["id"], replay["event_id"], replay["total"]) == (first["id"], first["event_id"], first["total"])
        assert rank[replay["state"]] >= rank[first["state"]] and replay["completed"] >= first["completed"], (first, replay)
        return
    bare = isinstance(first, dict) and set(first) == {"method", "url", "fields", "expires_at"}
    upload = first if bare else first.get("upload") if isinstance(first, dict) else None
    if not upload:
        assert replay == first
        return
    again = replay if bare else replay["upload"]  # a bare descriptor (upload refresh) IS the signed part
    if not bare:
        assert {k: v for k, v in replay.items() if k != "upload"} == {k: v for k, v in first.items() if k != "upload"}
    assert (again["method"], again["url"]) == (upload["method"], upload["url"])
    assert set(again["fields"]) == set(upload["fields"])
    assert _stable(again["fields"]) == _stable(upload["fields"])  # includes the identical object key
    if "policy" in upload["fields"]:
        assert _conditions(again["fields"]["policy"]) == _conditions(upload["fields"]["policy"])
    expires = again["expires_at"]
    expires = parse_datetime(expires) if isinstance(expires, str) else expires
    assert expires > timezone.now()
