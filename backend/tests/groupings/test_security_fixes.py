"""Decision 960 security-review fixes (a)-(f): one regression test per in-app finding."""
import pytest
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.groupings import assign, scope, smart, smart_facts
from apps.groupings.models import GroupingValue, SmartGroup
from apps.groupings.smart_schema import SmartGroupError, validate
from apps.makerspaces.models import MakerspaceMembership
from tests.groupings.test_groupings_scope import World, world  # noqa: F401
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db]


def test_a_smart_group_writes_are_space_wide_only(world):  # noqa: F811
    world.scope_lead(world.north)
    lead = authenticated_client(world.lead)
    admin = authenticated_client(world.admin)
    listing = reverse("admin-smart-groups", kwargs={"makerspace_id": world.space.pk})
    assert lead.post(listing, {"name": "x", "definition": {"all": []}}, format="json").status_code == 403
    made = admin.post(listing, {"name": "shared", "definition": {"all": []}}, format="json")
    assert made.status_code == 201
    detail = reverse("admin-smart-group", kwargs={"makerspace_id": world.space.pk, "pk": made.data["id"]})
    assert lead.patch(detail, {"name": "renamed"}, format="json").status_code == 403
    for name in ("admin-smart-group-archive", "admin-smart-group-restore"):
        assert lead.post(reverse(name, kwargs={"makerspace_id": world.space.pk, "pk": made.data["id"]})).status_code == 403
    assert lead.get(detail).status_code == 200  # reading and previewing stay open


def test_b_unicode_digits_are_refused_not_a_500(world):  # noqa: F811
    client = authenticated_client(world.admin)
    url = reverse("admin-member-register", kwargs={"makerspace_id": world.space.pk})
    for query in ("?grouping=%C2%B2:%C2%B2", "?smart_group=%C2%B2", "?grouping=1:99999999999999999999"):
        response = client.get(url + query)
        assert response.status_code == 200, (query, response.status_code)
    world.region.ask_on_join = True
    world.region.save()
    with pytest.raises(ValidationError):
        assign.clean_join_values(world.space, {str(world.region.pk): "²"})
    with pytest.raises(ValidationError):
        assign.clean_join_values(world.space, {"²": 1})


def test_c_a_blank_path_never_widens_a_scope(world):  # noqa: F811
    world.scope_lead(world.north)
    GroupingValue.objects.filter(pk=world.north.pk).update(path="")  # a corrupt / imported row
    assert scope.rules_for(world.lead, world.space.pk, "manage_members") == {world.region.pk: []}
    assert world.visible() == {}  # nothing, not everything
    with pytest.raises(Exception) as err:
        assign.set_staff_scope(world.admin, world.lead_row, [world.north.pk])
    assert err.value.detail["code"] == "grouping_value_missing"
    assert not scope.value_in_scope(world.lead, world.space.pk, world.north, "manage_members")


def test_d_action_none_is_not_lifted_by_an_unrelated_org_grant(world, monkeypatch):  # noqa: F811
    world.scope_lead(world.north)
    import apps.makerspaces.member_unit_scope as unit_scope
    monkeypatch.setattr(unit_scope, "_org_confers", lambda actor, space_id, action: True)
    assert scope.rules_for(world.lead, world.space.pk, None) is not None
    assert scope.rules_for(world.lead, world.space.pk, "manage_members") is None  # a matching grant still lifts it


def test_e_feed_drops_own_actions_about_members_now_out_of_scope(world):  # noqa: F811
    inside = world.members["north_novice"]
    world.scope_lead(world.north)
    assign.set_member_value(world.lead, inside, world.level.pk, world.expert.pk, action="manage_members")
    assign.set_member_value(world.admin, inside, world.region.pk, world.south.pk)
    rows = authenticated_client(world.lead).get(reverse("admin-activity", kwargs={"makerspace_id": world.space.pk})).data["results"]
    assert inside.pk not in {row["member_id"] for row in rows}


def test_f_answer_and_age_leaves_are_bounded_and_decrypt_once(world, monkeypatch):  # noqa: F811
    answer = lambda key: {"field": "answer", "key": key, "op": "not_empty"}  # noqa: E731
    with pytest.raises(SmartGroupError):
        validate({"all": [answer("a"), answer("b"), answer("c"), {"field": "age", "op": "gte", "value": 1}]}, world.space)
    group = SmartGroup(makerspace=world.space, name="t", definition={"any": [answer("a"), answer("b"),
                                                                              {"field": "age", "op": "gte", "value": 1}]})
    calls = []
    real = smart_facts.answer_and_age_facts
    monkeypatch.setattr(smart_facts, "answer_and_age_facts", lambda *a, **k: calls.append(1) or real(*a, **k))
    list(smart.smart_group_queryset(group, world.space).values_list("pk", flat=True))
    assert len(calls) == 1
    monkeypatch.setattr(smart, "MAX_PYTHON_CANDIDATES", 1)
    with pytest.raises(SmartGroupError):
        list(smart.smart_group_queryset(group, world.space).values_list("pk", flat=True))
