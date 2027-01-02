"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): superadmin account disable, enable and two-step reset."""

import pytest
from django.urls import reverse

from apps.accounts.models import User
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space, root_client
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff platform 19!"


def _url(name, pk):
    return reverse(name, kwargs={"pk": pk})


def test_platform_account_routes_by_account_state():
    space = live_space("fsp-space", MODULE_KEYS)
    person = make_member(space, username="fsp-person")
    root = root_client(verified=True)
    disable, enable = _url("admin-platform-account-disable", person.pk), _url("admin-platform-account-enable", person.pk)
    reset = _url("admin-platform-account-reset-two-step", person.pk)
    assert root.post(enable, format="json").status_code == 400  # enabled: nothing to undo
    assert root.post(disable, {"reason": "ab"}, format="json").status_code == 400  # a reason is required
    assert root.post(disable, {"reason": "Left the programme"}, format="json").status_code == 200  # enabled
    assert User.objects.get(pk=person.pk).is_active is False
    assert root.post(disable, {"reason": "Left again"}, format="json").status_code == 400  # already disabled
    assert root.post(reset, {"reason": "Lost the phone"}, format="json").status_code == 200  # disabled: still resettable
    assert root.post(enable, format="json").status_code == 200  # disabled
    assert User.objects.get(pk=person.pk).is_active is True
    assert root.post(reset, {"reason": "Lost the phone"}, format="json").status_code == 200  # enabled
    assert root.post(reset, {"reason": "x"}, format="json").status_code == 400  # a reason is required
    assert root.post(_url("admin-platform-account-disable", 2147483647), {"reason": "Unknown id"},
                     format="json").status_code == 404


def test_platform_account_routes_refuse_every_tenant_role():
    space = live_space("fsp-roles", MODULE_KEYS)
    person = make_member(space, username="fsp-target")
    calls = [("post", _url("admin-platform-account-disable", person.pk), {"reason": "Not allowed"}),
             ("post", _url("admin-platform-account-enable", person.pk), {}),
             ("post", _url("admin-platform-account-reset-two-step", person.pk), {"reason": "Not allowed"})]
    for slug in ("space_manager", "machine_manager", "inventory_manager"):
        api = client_for(make_staff(space, username=f"fsp-{slug}", password=PASSWORD, role_slug=slug,
                                    access_status="active"), space, False)
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (slug, path)
    assert User.objects.get(pk=person.pk).is_active is True
