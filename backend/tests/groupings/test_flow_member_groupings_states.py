"""FLOW-MEMBER (decision 1133): groupings edited in every state.

Archiving a smart group a live plan renews by would silently stop every renewal on that plan (an archived group fails
closed), so it is refused with 409 `smart_group_in_use` naming the plans.
"""
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.makerspaces.models import MembershipPlan
from tests.accounts.account_factories import make_staff
from tests.groupings.test_groupings_api import url, world  # noqa: F401
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def _group(client, space, name="Renewers"):
    created = client.post(url("admin-smart-groups", space), {"name": name, "definition": {"all": []}}, format="json")
    assert created.status_code == 201, created.content
    return created.data["id"]


def _plan(space, group_id, archived=False):
    from django.utils import timezone
    from apps.groupings.models import SmartGroup
    return MembershipPlan.objects.create(
        makerspace=space, name=f"Plan {group_id} {archived}", interval="monthly", amount=Decimal("5.00"),
        currency="usd", renewal_smart_group=SmartGroup.objects.get(pk=group_id),
        archived_at=timezone.now() if archived else None)


def test_archiving_a_group_a_live_plan_renews_by_is_refused_naming_the_plan(world):  # noqa: F811
    space, _admin, client = world
    group = _group(client, space)
    plan = _plan(space, group)
    refused = client.post(url("admin-smart-group-archive", space, pk=group))
    assert refused.status_code == 409 and str(refused.data["code"]) == "smart_group_in_use"
    assert list(refused.data["plan_ids"]) == [plan.pk]
    assert client.get(url("admin-smart-groups", space)).data  # still listed, unarchived
    from apps.groupings.models import SmartGroup
    assert SmartGroup.objects.get(pk=group).archived_at is None


def test_archive_is_allowed_once_no_live_plan_uses_the_group(world):  # noqa: F811
    space, _admin, client = world
    group = _group(client, space)
    _plan(space, group, archived=True)  # an archived plan no longer renews anyone
    assert client.post(url("admin-smart-group-archive", space, pk=group)).status_code == 200
    assert client.post(url("admin-smart-group-archive", space, pk=group)).status_code == 200  # idempotent
    assert client.post(url("admin-smart-group-restore", space, pk=group)).status_code == 200


def test_group_routes_by_state_roles_and_tenancy(world):  # noqa: F811
    space, _admin, client = world
    group = _group(client, space, "Guarded")
    assert client.patch(url("admin-smart-group", space, pk=group), {"description": "d"}, format="json").status_code == 200
    assert client.post(url("admin-smart-group-archive", space, pk=group)).status_code == 200
    assert client.patch(url("admin-smart-group", space, pk=group), {"description": "e"}, format="json").status_code == 200
    reader = authenticated_client(make_staff(space, username="fm-grp-reader", role_slug="inventory_manager"))
    for name in ("admin-smart-group-archive", "admin-smart-group-restore"):
        assert reader.post(url(name, space, pk=group)).status_code == 403
    other = live_space("fm-grp-other", MODULE_KEYS)
    outsider = authenticated_client(make_staff(other, username="fm-grp-outsider"))
    for name in ("admin-smart-group-archive", "admin-smart-group-restore"):
        assert outsider.post(url(name, other, pk=group)).status_code == 404  # a foreign id is the same 404


def test_dimension_and_value_archive_restore_in_each_state(world):  # noqa: F811
    space, _admin, client = world
    dim = client.post(url("admin-grouping-dimensions", space), {"name": "Zone", "kind": "tree"}, format="json").data["id"]
    root = client.post(url("admin-grouping-value-create", space, pk=dim), {"name": "North"}, format="json").data["id"]
    kid = client.post(url("admin-grouping-value-create", space, pk=dim),
                      {"name": "Hill", "parent_id": root}, format="json").data["id"]
    assert client.post(url("admin-grouping-value-archive", space, pk=root)).status_code == 400  # has live child
    assert client.post(url("admin-grouping-value-archive", space, pk=kid)).status_code == 200
    assert client.post(url("admin-grouping-value-archive", space, pk=root)).status_code == 200
    assert client.post(url("admin-grouping-value-restore", space, pk=kid)).status_code == 400  # parent archived
    assert client.post(url("admin-grouping-value-restore", space, pk=root)).status_code == 200
    assert client.post(url("admin-grouping-dimension-archive", space, pk=dim)).status_code == 200
    created = client.post(url("admin-grouping-value-create", space, pk=dim), {"name": "East"}, format="json")
    assert created.status_code == 400 and str(created.data["code"]) == "grouping_dimension_archived"
    assert client.post(url("admin-grouping-dimension-restore", space, pk=dim)).status_code == 200
