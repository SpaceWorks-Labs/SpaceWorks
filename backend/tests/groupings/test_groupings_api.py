"""Decision 960 (groupings): staff routes, switch gating, audit and the join-form hook."""
import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.audit.models import AuditLog
from apps.groupings import assign, services
from apps.groupings.models import GroupingValue, MembershipGroupingValue, RequestGroupingValue
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def url(name, space, **kw):
    return reverse(name, kwargs={"makerspace_id": space.pk, **kw})


@pytest.fixture
def world():
    space = live_space("grapi-space", MODULE_KEYS)
    admin = make_staff(space, username="grapi-admin")
    return space, admin, authenticated_client(admin)


def test_dimension_value_lifecycle_is_audited(world):
    space, admin, client = world
    created = client.post(url("admin-grouping-dimensions", space), {"name": "Region", "kind": "tree"}, format="json")
    assert created.status_code == 201, created.content
    dim = created.data["id"]
    root = client.post(url("admin-grouping-value-create", space, pk=dim), {"name": "South"}, format="json")
    child = client.post(url("admin-grouping-value-create", space, pk=dim),
                        {"name": "Kochi", "parent_id": root.data["id"]}, format="json")
    assert child.data["path"] == "/south/kochi/"
    assert client.post(url("admin-grouping-value-archive", space, pk=root.data["id"])).status_code == 400
    assert client.post(url("admin-grouping-value-archive", space, pk=child.data["id"])).status_code == 200
    listing = client.get(url("admin-grouping-dimensions", space))
    assert [v["name"] for v in listing.data["dimensions"][0]["values"]] == ["South"]
    actions = set(AuditLog.objects.filter(makerspace=space).values_list("action", flat=True))
    assert {"grouping.dimension_created", "grouping.value_created", "grouping.value_archived"} <= actions


def test_a_flat_dimension_refuses_nesting_and_duplicates(world):
    space, admin, _ = world
    flat = services.create_dimension(admin, space, name="Level")
    value = services.create_value(admin, flat, name="Novice")
    with pytest.raises(Exception) as err:
        services.create_value(admin, flat, name="Deep", parent_id=value.pk)
    assert err.value.detail["code"] == "grouping_not_a_tree"
    with pytest.raises(Exception) as err:
        services.create_value(admin, flat, name="novice")
    assert err.value.detail["code"] == "grouping_name_taken"


def test_switch_off_is_404_and_no_action_is_403(world):
    space, admin, client = world
    reader = make_staff(space, username="grapi-reader", role_slug="inventory_manager")
    assert authenticated_client(reader).post(
        url("admin-grouping-dimensions", space), {"name": "X"}, format="json").status_code == 403
    space.enabled_features = [f for f in space.enabled_features if f != "membership.groupings"]
    space.save()
    assert client.get(url("admin-grouping-dimensions", space)).status_code == 404
    assert client.get(url("admin-smart-groups", space)).status_code == 404


def test_other_tenants_staff_get_404(world):
    space, _, _ = world
    other = live_space("grapi-other", MODULE_KEYS)
    outsider = authenticated_client(make_staff(other, username="grapi-outsider"))
    assert outsider.get(url("admin-grouping-dimensions", space)).status_code in (403, 404)


def test_smart_group_routes_validate_and_preview(world):
    space, admin, client = world
    bad = client.post(url("admin-smart-groups", space), {"name": "x", "definition": {"field": "zzz", "op": "in"}},
                      format="json")
    assert bad.status_code == 400 and bad.data["code"] == "smart_group_invalid"
    ok = client.post(url("admin-smart-groups", space), {"name": "Everyone", "definition": {"all": []}}, format="json")
    assert ok.status_code == 201
    preview = client.get(url("admin-smart-group-preview", space, pk=ok.data["id"]))
    assert preview.status_code == 200 and preview.data["count"] == 0
    dup = client.post(url("admin-smart-groups", space), {"name": "Everyone", "definition": {"all": []}}, format="json")
    assert dup.status_code == 400 and dup.data["code"] == "smart_group_name_taken"


def test_join_form_values_are_validated_recorded_and_applied_once(world):
    space, admin, _ = world
    required = services.create_dimension(admin, space, name="Region", required_on_join=True)
    south = services.create_value(admin, required, name="South")
    hidden = services.create_dimension(admin, space, name="Internal")
    secret = services.create_value(admin, hidden, name="Gold")
    assert [d["name"] for d in assign.join_dimensions(space)] == ["Region"]  # not asked => not shown
    with pytest.raises(ValidationError):
        assign.clean_join_values(space, {})
    with pytest.raises(ValidationError):
        assign.clean_join_values(space, {str(required.pk): secret.pk})
    with pytest.raises(ValidationError):
        assign.clean_join_values(space, {str(hidden.pk): secret.pk})
    chosen = assign.clean_join_values(space, {str(required.pk): south.pk})
    user = make_member(space, username="grapi-joiner")
    row = MembershipRequest.objects.create(makerspace=space, user=user, kind="request", state="requested",
                                           requested_by=user)
    assign.record_request_values(row, chosen)
    membership = MakerspaceMembership.objects.get(makerspace=space, user=user)
    assert assign.apply_request_values(membership, row, admin) == [required.pk]
    assert assign.apply_request_values(membership, row, admin) == []  # never overwrites
    assert MembershipGroupingValue.objects.get(membership=membership).value_id == south.pk
    assert RequestGroupingValue.objects.filter(request=row).count() == 1
    assert AuditLog.objects.filter(action="membership.grouping_changed", makerspace=space).count() >= 1


def test_join_values_are_inert_while_the_switch_is_off(world):
    space, admin, _ = world
    space.enabled_features = [f for f in space.enabled_features if f != "membership.groupings"]
    space.save()
    assert assign.join_dimensions(space) == []
    assert assign.clean_join_values(space, {"1": 1}) is None
    assert GroupingValue.objects.count() == 0


def test_member_reads_only_their_own_asked_dimensions(world):
    space, admin, _ = world
    asked = services.create_dimension(admin, space, name="Region", ask_on_join=True)
    private = services.create_dimension(admin, space, name="Internal")
    south = services.create_value(admin, asked, name="South")
    gold = services.create_value(admin, private, name="Gold")
    user = make_member(space, username="grapi-self")
    membership = MakerspaceMembership.objects.get(makerspace=space, user=user)
    assign.set_member_value(admin, membership, asked.pk, south.pk)
    assign.set_member_value(admin, membership, private.pk, gold.pk)
    name = "member-my-groupings"
    client = authenticated_client(user)
    response = client.get(reverse(name, kwargs={"makerspace_id": space.pk}))
    assert response.status_code == 200
    assert response.data == [{"dimension_id": asked.pk, "dimension": "Region", "value_id": south.pk, "value": "South"}]
    stranger = authenticated_client(make_member(live_space("grapi-else", MODULE_KEYS), username="grapi-stranger"))
    assert stranger.get(reverse(name, kwargs={"makerspace_id": space.pk})).status_code == 404
    space.enabled_features = [f for f in space.enabled_features if f != "membership.groupings"]
    space.save()
    assert client.get(reverse(name, kwargs={"makerspace_id": space.pk})).status_code == 404
