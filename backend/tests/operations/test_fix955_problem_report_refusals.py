"""FIX-955 (REVIEW-DEEPUX 3): one refusal order for problem-report list, resolve and triage (decisions 448/673):
no standing 404, the reports-module 404 before any 403, then standing without EDIT_INVENTORY is 403."""
import pytest

from apps.accounts import rbac
from apps.makerspaces.models import Makerspace
from tests.audit_explorer_helpers import custom_role_member
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db

ROUTES = (("get", "problem-reports"), ("post", "problem-reports/1/resolve"), ("post", "problem-reports/1/triage"))


def _call(user, space, method, path):
    return getattr(authenticated_client(user), method)(f"/api/v1/admin/makerspace/{space.pk}/{path}", {}, format="json")


def _world(slug):
    space = make_space(slug)
    reader = custom_role_member(space, f"{slug}-reader", [rbac.Action.VIEW_INVENTORY])  # standing, no EDIT_INVENTORY
    return space, reader


@pytest.mark.parametrize("method,path", ROUTES)
def test_standing_without_the_action_is_403_when_the_module_is_on(method, path):
    space, reader = _world(f"f955-pr-on-{len(path)}")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"reports"})
    space.save(update_fields=["enabled_modules"])
    response = _call(reader, space, method, path)
    assert response.status_code == 403 and response.json()["code"] == "permission_denied", response.content


@pytest.mark.parametrize("method,path", ROUTES)
def test_module_off_is_404_before_the_missing_action_403(method, path):
    space, reader = _world(f"f955-pr-off-{len(path)}")
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted(set(space.enabled_modules or []) - {"reports"}))
    assert _call(reader, space, method, path).status_code == 404


@pytest.mark.parametrize("method,path", ROUTES)
def test_no_standing_is_404(method, path):
    space, _reader = _world(f"f955-pr-none-{len(path)}")
    assert _call(make_user(f"f955-stranger-{len(path)}"), space, method, path).status_code == 404
