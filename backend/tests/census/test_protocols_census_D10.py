"""Non-DRF write protocols: exact responses, no skips, no domain-state exemption."""
import ast
import inspect
import textwrap

import pytest
from django.test import override_settings
from django.db import connection
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from tests.census.adapters.d10_protocols import (
    WRITES, allowed_methods, assert_oauth_protocol, classification, concrete_path, non_drf_mounts,
)
from tests.modules.switch_matrix_object_helpers import _no_write

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_platform]


def test_every_non_drf_write_has_a_reviewed_protocol_classification():
    missing = [f"{method} {mount.key}" for mount in non_drf_mounts() for method in WRITES
               if classification(mount, method) == "unreviewed"]
    assert missing == [], {"missing_non_drf_protocol_cases": missing}


@pytest.mark.parametrize("mount", non_drf_mounts(), ids=lambda mount: mount.key)
@pytest.mark.parametrize("method", WRITES)
@override_settings(CONTROL_PLANE_PROXY=False, CONTROL_PLANE_TUNNEL=False)
def test_each_non_drf_write_preserves_rows_and_its_exact_protocol(mount, method):
    kind = classification(mount, method)
    assert kind != "unreviewed", {"missing_non_drf_protocol_case": f"{method} {mount.key}"}
    if kind in {"oauth_consent_redirect", "oauth_throttle"}:
        audits = AuditLog.objects.count()
        with connection.execute_wrapper(_no_write):
            assert_oauth_protocol(mount, method, kind)
        assert AuditLog.objects.count() == audits
        return
    path = concrete_path(mount)
    audits = AuditLog.objects.count()
    # Guard the entire anonymous HTTP call, including middleware. Avoid hashing
    # every product table for every control alias; every attempted SQL write fails.
    with connection.execute_wrapper(_no_write):
        response = APIClient().generic(method, path, data=b"", REMOTE_ADDR="203.0.113.9")
    if kind == "external_control":
        assert (response.status_code, response.content) == (404, b"Not found.")
        assert response["Content-Type"] == "text/plain"
        assert "Location" not in response
    elif kind == "method_not_allowed":
        assert (response.status_code, response.content) == (405, b"")
        assert response["Allow"] == allowed_methods(mount)
    else:
        assert kind == "static_docs"
        # docs_root has one literal HTML response and no method-dependent state.
        # Pin the actual body as well as its response type, rather than a loose 2xx.
        tree = ast.parse(textwrap.dedent(inspect.getsource(inspect.unwrap(mount.callback))))
        bodies = [node.args[0].value for node in ast.walk(tree) if isinstance(node, ast.Call)
                  and isinstance(node.func, ast.Name) and node.func.id == "HttpResponse"
                  and node.args and isinstance(node.args[0], ast.Constant)]
        assert len(bodies) == 1
        assert (response.status_code, response.content) == (200, bodies[0].encode())
        assert response["Content-Type"] == "text/html"
    # Non-DRF text/HTML has no DRF error-code envelope. Exact bytes above are its
    # protocol; do not manufacture a permission_denied/not_found JSON code.
    assert AuditLog.objects.count() == audits
