"""Exact list admission and audit diagnostics; never exclude read-side audit rows."""
import pytest

from apps.audit.models import AuditLog
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from apps.tenant_rls.constants import RLS_SAMPLE_EVERY


class NativePublicReadAdmissionError(AssertionError):
    """Only the log-confirmed legacy native public-read refusal may xfail."""


# `public-inventory-categories` left this table when surface_policy._LEGACY_PUBLIC_READS admitted it for the native client.
NATIVE_READ_DEFECTS = {
    "public-makerspaces":
        "CENSUS-D10-7: surface_policy.py:220 admits only legacy public-inventory, not the directory",
}


def assert_list_admitted(response, world, name, request, before, audits):
    if world.native and name in NATIVE_READ_DEFECTS:
        request.node.add_marker(pytest.mark.xfail(
            strict=True, raises=NativePublicReadAdmissionError, reason=NATIVE_READ_DEFECTS[name]))
        if response_pair(response) == (403, "permission_denied"):
            assert response.data["detail"] == "A delegated authority source is required."
            # An unrelated mutation must fail normally, rather than hide in this pin.
            assert AuditLog.objects.count() == audits
            assert snapshot(authenticated_read=True) == before
            raise NativePublicReadAdmissionError(f"{name}: expected (200, None), got (403, permission_denied)")
    assert response_pair(response) == (200, None), (name, response.data)


def assert_audit_count(expected, *, route, offset):
    # Middleware's sampled capability audit is seeded before the list baseline.
    # Keep every subsequent audit observable; do not exempt the audit table.
    assert AuditLog.objects.count() == expected, {
        "route": route,
        "expected_count": expected,
        "actual_count": AuditLog.objects.count(),
        "new_audits": list(AuditLog.objects.order_by("pk").values(
            "action", "actor_id", "makerspace_id", "target_type", "target_id", "meta")[offset:]),
    }


def seed_read_boundary(route):
    """Prepare the registered RLS capability's first-use audit before the baseline.

    INVARIANTS.md's Row-level security backstop requires first use then 1 in 500
    (capabilities.py:97-121). Reset its public sampling fixture, use the owning
    function and assert the entire audit payload. No RLS/auth gate is patched.
    List cases make at most 14 subsequent calls, below the next sample boundary.
    """
    from apps.tenant_rls.capabilities import (
        ROUTE_CAPABILITIES, capability_binding, reset_sampling,
    )

    capability = ROUTE_CAPABILITIES.get(route)
    if capability is None:
        return
    assert RLS_SAMPLE_EVERY == 500
    reset_sampling()
    offset = AuditLog.objects.count()
    binding = capability_binding(capability, label=route, actor_kind="anonymous")
    assert (binding.capability, binding.label) == (capability, route)
    assert list(AuditLog.objects.order_by("pk").values(
        "action", "actor_id", "makerspace_id", "target_type", "target_id", "meta")[offset:]) == [{
            "action": "rls.capability_used", "actor_id": None, "makerspace_id": None,
            "target_type": "", "target_id": "", "meta": {
                "capability": capability, "path": route, "actor_kind": "anonymous"},
        }]
