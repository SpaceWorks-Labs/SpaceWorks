"""Round 32 lane D shard 08 (decisions 627, 760, 1016): storage capability proofs and the outbound body reader (S3 and HTTP doubles, real function bodies).

* ``verification.verified_state``  a proof is expired when ``verified_at <= now - ttl`` (inclusive: exactly one TTL old is expired, one microsecond younger is still live)
* ``verification.verify_and_save`` (persisted, outside a transaction) a successful qualification stamps ``verified_at`` with the call instant and the audit row
* ``operation_probes.probe_object_lock``  the retention date is ``now + retention_seconds`` floored to the whole second (so ``end - 1us`` + 60 s lands on the previous second) and the read-back must match
* ``outbound_http._read_body``  the monotonic deadline is checked before every read: below it the body is read, at it (``>=``) the call times out
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from tests.census.ad_common_census_D04 import edges, freeze
from tests.census.scenarios_census_D04 import EDGE, key

TTL = 900


def _host(patch):
    from django.conf import settings
    for name, value in (("SPACEWORKS_DEPLOYMENT_MODE", "host"), ("SPACEWORKS_DEPLOYMENT_PROFILE", "full"), ("STORAGE_CAPABILITIES_FILE", ""), ("STORAGE_CAPABILITY_TTL_SECONDS", TTL)):
        patch.setattr(settings, name, value, raising=False)


def verified_state(case, patch):
    from apps.storage_capabilities import verification
    from apps.storage_capabilities.contracts import CapabilityError
    from tests.cloud.storage.test_contracts import contract
    from tests.cloud.storage.test_verification import state
    _host(patch)
    value, at = contract(), case.bounds[1]
    states = Mock()
    patch.setattr(verification, "_states", lambda: states)
    freeze(patch, at)
    for verified, live in ((at - timedelta(seconds=TTL) - EDGE, False), (at - timedelta(seconds=TTL), False), (at - timedelta(seconds=TTL) + EDGE, True)):
        states.filter.return_value.first.return_value = state(value, verified_at=verified)
        if live:
            assert verification.verified_state(value).verified_at == verified, (case.name, verified)
        else:
            with pytest.raises(CapabilityError, match="expired"):
                verification.verified_state(value)


def verify_and_save(case, patch):
    from django.apps import apps
    from apps.storage_capabilities import operation_probes, probes, upload_probes, verification
    from tests.cloud.storage.test_contracts import contract
    _host(patch)
    value = contract(versioning="enabled", list_delete_versions=True, conditional_create=False)
    patch.setattr(probes, "inspect_bucket", lambda *args: {"versioning": "enabled"})
    patch.setattr(operation_probes, "probe_object_operations", lambda *args: {})
    patch.setattr(upload_probes, "probe_upload_methods", lambda *args: {"presign_methods": ["put"]})
    s3 = Mock(meta=NS(endpoint_url=value.identity.endpoint, region_name=value.identity.region))
    for at in edges(case):
        freeze(patch, at)
        verification.verify_and_save(s3, value)
        record = apps.get_model("operations", "StorageCapabilityState").objects.get(identity_fingerprint=value.identity.fingerprint)
        assert record.verified_at == at, (case.name, at)


def object_lock(case, patch):
    from apps.storage_capabilities import operation_probes
    from botocore.exceptions import ClientError
    from tests.cloud.storage.test_contracts import contract
    patch.setattr("apps.audit.services.record", Mock())
    value = contract(versioning="enabled", list_delete_versions=True, object_lock=True)
    for at in edges(case):
        freeze(patch, at)
        expected = (at + timedelta(seconds=60)).replace(microsecond=0)
        s3 = Mock()
        s3.put_object.return_value = {"VersionId": "locked-version"}
        s3.get_object_retention.return_value = {"Retention": {"Mode": "COMPLIANCE", "RetainUntilDate": expected}}
        s3.delete_object.side_effect = ClientError({"Error": {"Code": "AccessDenied"}}, "DeleteObject")
        result = operation_probes.probe_object_lock(s3, value, mode="COMPLIANCE")
        assert s3.put_object.call_args.kwargs["ObjectLockRetainUntilDate"] == expected, (case.name, at)
        assert result["lock_probe_retained_until"] == expected.isoformat() and result["lock_probe_retention_seconds"] == 60, (case.name, at)
        s3.get_object_retention.return_value = {"Retention": {"Mode": "COMPLIANCE", "RetainUntilDate": expected + timedelta(seconds=1)}}
        with pytest.raises(operation_probes.CapabilityError, match="object_lock_unproven"):
            operation_probes.probe_object_lock(s3, value, mode="COMPLIANCE")


def read_body(case, patch):
    from apps import outbound_http
    deadline = 1000.0
    for reading, reads in ((deadline - 0.001, True), (deadline, False), (deadline + 0.001, False)):
        patch.setattr(outbound_http, "time", NS(monotonic=lambda: reading))
        chunks = iter((b"abc", b""))
        response = NS(read1=lambda size: next(chunks))
        if reads:
            assert outbound_http._read_body(response, 100, deadline) == b"abc", (case.name, reading)
        else:
            with pytest.raises(outbound_http.OutboundError) as caught:
                outbound_http._read_body(response, 100, deadline)
            assert str(caught.value) == "timeout", (case.name, reading)


_S = "storage_capabilities."
CASES = {
    key(_S + "verification", "verified_state"): verified_state,
    key(_S + "verification", "verify_and_save"): verify_and_save,
    key(_S + "operation_probes", "probe_object_lock"): object_lock,
    "apps/outbound_http.py::_read_body": read_body,
}
TRANSACTIONAL_CASES = {key(_S + "verification", "verify_and_save")}
