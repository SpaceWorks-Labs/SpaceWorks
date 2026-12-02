"""Console structural auth census and live bulk-decision boundary census."""
import ast
import inspect
from datetime import timedelta
from functools import lru_cache

import pytest
from django.urls import get_resolver, reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts import mfa_grace
from apps.accounts.claim_pre_auth_guard import view_authenticates_claims
from apps.accounts.claim_route_types import Refused
from apps.accounts.claim_routes import policy_for
from apps.accounts.models_mfa_grace import StaffMfaGrace
from apps.accounts.staff_identity import require_staff_mfa
from apps.admin_api.bulk_decisions import BulkIds, _BulkView
from apps.admin_api.permissions import IsActiveStaff, IsActiveSuperAdmin
from apps.admin_api.search import SearchInput
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, _methods, _walk, live_space
from tests.modules.switch_matrix_object_helpers import object_world, response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.operations.route_support_cx11b_g4 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_staff_admin]


@lru_cache(maxsize=1)
def console_routes():
    # Crawl once per process. The URL resolver is the source of operations.
    return tuple((path, entry, method) for path, entry in _walk(get_resolver().url_patterns)
        if ("/" + path).startswith("/api/v1/admin/")
        and getattr(getattr(entry.callback, "cls", None), "__module__", "").startswith("apps.admin_api.")
        for method in sorted(_methods(entry.callback)))


@lru_cache(maxsize=1)
def bulk_routes():
    return tuple((entry, decision) for _, entry, method in console_routes()
        if method == "POST" and issubclass(entry.callback.cls, _BulkView)
        for node in ast.walk(ast.parse(inspect.getsource(entry.callback.cls)))
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "decision"
        and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Tuple)
        for decision in ast.literal_eval(node.comparators[0]))


def test_every_console_operation_authenticates_and_refuses_claim_sessions():
    assert console_routes(), "Console resolver census disappeared"
    for path, entry, method in console_routes():
        view = entry.callback.cls
        assert view_authenticates_claims(view), (path, method)
        assert isinstance(policy_for(entry.name, method), Refused), (path, method)
        assert view.permission_classes, (path, method)


def test_every_staff_console_route_uses_exact_expired_grace_refusal():
    space = live_space("r3d-console-mfa", MODULE_KEYS)
    actor = staff_account(space, "r3d-console-unenrolled", "space_manager")
    mfa_grace.open_grace(actor)
    now = timezone.now()
    StaffMfaGrace.objects.filter(user=actor).update(started_at=now - timedelta(days=4), ends_at=now - timedelta(days=1))
    before = snapshot()
    for _, entry, method in console_routes():
        if not any(issubclass(permission, IsActiveStaff) for permission in entry.callback.cls.permission_classes):
            continue
        # This is the shared gate contract. The structural census above proves
        # that every callback retains the central JWT authenticator.
        with pytest.raises(PermissionDenied) as raised:
            require_staff_mfa(actor, {}, route=entry.name)
        assert raised.value.status_code == 403, (entry.name, method)
        assert str(raised.value.detail["code"]) == "mfa_enrollment_required", (entry.name, method)
    assert snapshot() == before


def test_bulk_census_matches_every_mounted_bulk_class_and_every_decision():
    from apps.admin_api import bulk_decisions
    declared = {value for value in vars(bulk_decisions).values() if isinstance(value, type)
        and issubclass(value, _BulkView) and value is not _BulkView}
    assert {entry.callback.cls for entry, _ in bulk_routes()} == declared
    pairs = [(entry.name, decision) for entry, decision in bulk_routes()]
    assert len(pairs) == len(set(pairs))
    assert set(BulkIds().fields) == {"ids", "reason"}, "New bulk input needs a boundary case"


def error_codes(value):
    if isinstance(value, dict):
        return {key: error_codes(item) for key, item in value.items()}
    if isinstance(value, list):
        return [error_codes(item) for item in value]
    return str(value.code)


@pytest.mark.parametrize("native", [False, True])
def test_every_bulk_route_and_decision_rejects_each_boundary_before_preparation(native):
    space, client, _ = object_world(native)
    fields = BulkIds().fields
    maximum, reason_max = fields["ids"].max_length, fields["reason"].max_length
    cases = [({"ids": []}, {"ids": ["empty"]}),
        ({"ids": [0]}, {"ids": {0: ["min_value"]}}),
        ({"ids": [900000, 900000]}, {"ids": ["invalid"]}),
        ({"ids": list(range(900000, 900001 + maximum))}, {"ids": ["max_length"]}),
        ({"ids": [900000], "reason": "x" * (reason_max + 1)}, {"reason": ["max_length"]})]
    for entry, decision in bulk_routes():
        kwargs = {"decision": decision}
        if "makerspace_id" in entry.pattern.converters:
            kwargs["makerspace_id"] = space.pk
        for body, expected in cases:
            before = snapshot()
            with no_domain_writes():
                response = client.post(reverse(entry.name, kwargs=kwargs), {"reason": "Reviewed", **body}, format="json")
            assert response_pair(response) == (400, None), (entry.name, decision, response.data)
            assert error_codes(response.data) == expected
            assert snapshot() == before
        for count in (1, maximum):
            body = {"ids": list(range(900000, 900000 + count)), "reason": "Reviewed"}
            serializer = BulkIds(data=body)
            assert serializer.is_valid(), serializer.errors
            assert serializer.validated_data["ids"] == body["ids"]


def test_search_serializer_census_pins_every_lower_and_upper_bound():
    fields = SearchInput().fields
    assert set(fields) == {"makerspace_id", "q", "limit"}
    baseline = {"makerspace_id": 1, "q": "🔧工具", "limit": 5}
    for name, field in fields.items():
        for bound in ("min", "max"):
            is_text = name == "q"
            edge = getattr(field, bound + ("_length" if is_text else "_value"))
            value = "工" * edge if is_text else edge
            serializer = SearchInput(data={**baseline, name: value})
            assert serializer.is_valid(), serializer.errors
            assert serializer.validated_data[name] == value
            outside = edge + (-1 if bound == "min" else 1)
            value = "工" * outside if is_text else outside
            serializer = SearchInput(data={**baseline, name: value})
            assert serializer.is_valid() is False
            assert error_codes(serializer.errors) == {name: [bound + ("_length" if is_text else "_value")]}


def test_every_staff_permission_class_refuses_inactive_and_suspended_principals():
    # Direct permission census is separate from real HTTP/domain role proofs.
    # Every new permission type must receive a case instead of inheriting a guess.
    permissions = {permission for _, entry, _ in console_routes()
        for permission in entry.callback.cls.permission_classes}
    for permission in sorted(permissions & {IsActiveStaff, IsActiveSuperAdmin}, key=lambda cls: cls.__name__):
        space = live_space("r3d-permission-" + permission.__name__.lower(), MODULE_KEYS)
        actor = staff_account(space, "r3d-permission-" + permission.__name__, "space_manager")
        for state in ("restricted", "suspended"):
            actor.access_status = state
            request = type("PermissionRequest", (), {"user": actor})()
            assert permission().has_permission(request, None) is False
        actor.access_status, actor.is_active = "active", False
        assert permission().has_permission(type("PermissionRequest", (), {"user": actor})(), None) is False
