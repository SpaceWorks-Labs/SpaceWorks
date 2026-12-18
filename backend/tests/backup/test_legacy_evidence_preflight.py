import hashlib
import json
from pathlib import PurePosixPath
import tarfile
from unittest.mock import Mock

import pytest

from apps.backup.import_preflight import ImportPreflightError, validate_import_preflight, verified_restore_objects
from apps.backup.outer_manifest import _digest_json
from tests.backup.import_preflight_test_support import (
    POSTGRES_MAJOR, SOURCE_HASH, make_import_fixture, preflight_kwargs,
)


def test_signed_v3_preflight_and_restore_recover_expired_evidence_beside_live_bytes(tmp_path, monkeypatch):
    fixture = make_import_fixture(tmp_path)
    live = {"bucket_kind": "private", "key": "evidence/live.jpg", "size": 4,
            "sha256": hashlib.sha256(b"live").hexdigest()}
    expired = {
        "bucket_kind": "private", "key": "evidence/expired.jpg", "makerspace_id": 7, "module_key": "",
        "retention_state": "expired", "object_expired_at": "2026-08-22T12:00:00+00:00", "expired_size_bytes": 37,
        "version_id": None, "size": 0, "sha256": "", "metadata": {}, "content_type": "", "headers": {},
    }
    fixture.members[f"objects/private/{live['key']}"] = b"live"
    fixture.manifest["object_ledgers"][0].update(count=2, digest=_digest_json([expired, live]))
    payloads = {**fixture.members, "keys/env.json": json.dumps(fixture.secrets, sort_keys=True).encode()}
    contents = [{"path": path, "size": len(payloads[path]), "sha256": hashlib.sha256(payloads[path]).hexdigest()}
                for path in sorted(payloads, key=PurePosixPath)]
    fixture.manifest["content_ledgers"][0].update(count=len(contents), digest=_digest_json(contents))
    fixture.write()

    def pg_restore(args, *, stdin, stdout, stderr, check, timeout):
        assert args == [
            "pg_restore", "--data-only", "--schema=public", "--table=evidence_evidenceobjectretentionstate",
            "--table=evidence_evidencephoto", "--file=-",
        ]
        assert stdin.read() == fixture.members["database.dump"]
        stdout.write(
            b"COPY public.evidence_evidencephoto (id, object_key, makerspace_id) FROM stdin;\n"
            b"1\tevidence/live.jpg\t7\n2\tevidence/expired.jpg\t7\n\\.\n"
            b"COPY public.evidence_evidenceobjectretentionstate "
            b"(evidence_id, status, object_expired_at, expired_size_bytes) FROM stdin;\n"
            b"2\texpired\t2026-08-22 12:00:00+00\t37\n\\.\n"
        )

    restore_client = Mock(side_effect=pg_restore)
    monkeypatch.setattr("apps.backup.legacy_evidence_facts.run", restore_client)
    monkeypatch.setattr("apps.backup.import_preflight.build_info", lambda: {"source_hash": SOURCE_HASH})
    monkeypatch.setattr("apps.backup.import_preflight.server_major", lambda: POSTGRES_MAJOR)

    result = validate_import_preflight(**preflight_kwargs(fixture))
    assert result.manifest == fixture.manifest
    extracted = tmp_path / "extracted"
    with tarfile.open(fixture.bundle) as bundle:
        bundle.extractall(extracted, filter="data")
    assert verified_restore_objects(result.manifest, extracted) == [live, expired]
    assert restore_client.call_count == 2

    fixture.members[f"objects/private/{live['key']}"] = b"fake"
    fixture.write(sign=False)
    with pytest.raises(ImportPreflightError) as refusal:
        validate_import_preflight(**preflight_kwargs(fixture))
    assert refusal.value.reason == "component_policy"
    assert restore_client.call_count == 2
