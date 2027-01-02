"""Decision 960 (groupings): smart-group evaluator and queryset compiler agree on every field."""
import json
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.groupings import assign, services
from apps.groupings.smart import evaluate, smart_group_queryset
from apps.groupings.smart_schema import SmartGroupError, validate
from apps.groupings.models import SmartGroup
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest, MembershipTerm
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.django_db]
NOW = timezone.now() + timedelta(minutes=5)


@pytest.fixture
def world():
    space = live_space("smart-space", MODULE_KEYS)
    admin = make_staff(space, username="sg-admin")
    region = services.create_dimension(admin, space, name="Region")
    north = services.create_value(admin, region, name="North")
    south = services.create_value(admin, region, name="South")
    plan_a = MembershipPlan.objects.create(makerspace=space, name="A", slug="a", interval="monthly", amount=0)
    plan_b = MembershipPlan.objects.create(makerspace=space, name="B", slug="b", interval="monthly", amount=0)
    rows = {}
    spec = {"a_north": (plan_a, north, 5, "pottery", 12), "b_south": (plan_b, south, 90, "wood", 40),
            "bare": (None, None, None, None, None)}
    for key, (plan, value, ends_in, craft, _) in spec.items():
        user = make_member(space, username=f"sg-{key}")
        row = MakerspaceMembership.objects.get(makerspace=space, user=user)
        if plan:
            MembershipTerm.objects.create(membership=row, plan=plan, starts_at=NOW - timedelta(days=30),
                                          ends_at=NOW + timedelta(days=ends_in))
            assign.set_member_value(admin, row, region.pk, value.pk)
            snapshot = {"answers": [{"id": "craft", "label": "Craft", "type": "text", "value": craft},
                                    {"id": "dob", "label": "DOB", "type": "date_of_birth",
                                     "value": f"{NOW.year - spec[key][4]}-01-01"}]}
            MembershipRequest.objects.create(makerspace=space, user=user, kind="request", state="active",
                                             requested_by=user, admission_managed=True,
                                             application_answers=json.dumps(snapshot))
        # NOW is fixed at import; in a long shard the row is created after it, outside "joined within 1 day".
        MakerspaceMembership.objects.filter(pk=row.pk).update(created_at=NOW - timedelta(hours=1))
        row.refresh_from_db()
        rows[key] = row
    return space, admin, region, north, south, plan_a, plan_b, rows


def both(space, rows, definition):
    group = SmartGroup(makerspace=space, name="t", definition=definition)
    compiled = set(smart_group_queryset(group, space, now=NOW).values_list("pk", flat=True))
    evaluated = {pk for pk, row in ((r.pk, r) for r in rows.values()) if evaluate(group, row, NOW)}
    assert compiled == evaluated, (definition, compiled, evaluated)
    return {k for k, r in rows.items() if r.pk in compiled}


def leaf(**kw):
    return kw


def test_every_field_evaluator_and_compiler_agree(world):
    space, _, region, north, south, plan_a, plan_b, rows = world
    assert both(space, rows, leaf(field="plan", op="in", value=[plan_a.pk])) == {"a_north"}
    assert both(space, rows, leaf(field="status", op="in", value=["active"])) == set(rows)
    assert both(space, rows, leaf(field="grouping", dimension=region.pk, op="in", value=[south.pk])) == {"b_south"}
    assert both(space, rows, leaf(field="grouping", dimension=region.pk, op="empty")) == {"bare"}
    assert both(space, rows, leaf(field="expires", op="within_next_days", value=30)) == {"a_north"}
    assert both(space, rows, leaf(field="expires", op="after", value=(NOW + timedelta(days=30)).date().isoformat())) == {"b_south"}
    assert both(space, rows, leaf(field="joined", op="within_last_days", value=1)) == set(rows)
    assert both(space, rows, leaf(field="answer", key="craft", op="eq", value="wood")) == {"b_south"}
    assert both(space, rows, leaf(field="answer", key="craft", op="contains", value="POT")) == {"a_north"}
    assert both(space, rows, leaf(field="answer", key="craft", op="not_empty")) == {"a_north", "b_south"}
    assert both(space, rows, leaf(field="age", op="gte", value=30)) == {"b_south"}
    assert both(space, rows, leaf(field="age", op="lt", value=30)) == {"a_north"}


def test_and_or_not_compose_including_null_safety(world):
    space, _, region, north, south, plan_a, plan_b, rows = world
    plan = leaf(field="plan", op="in", value=[plan_a.pk])
    assert both(space, rows, {"not": plan}) == {"b_south", "bare"}  # the member with no term is NOT on plan A
    assert both(space, rows, {"all": [{"not": plan}, leaf(field="grouping", dimension=region.pk, op="in",
                                                           value=[south.pk])]}) == {"b_south"}
    assert both(space, rows, {"any": [plan, leaf(field="answer", key="craft", op="eq", value="wood")]}) == {
        "a_north", "b_south"}
    assert both(space, rows, {"all": []}) == set(rows)
    assert both(space, rows, {"not": {"all": []}}) == set()
    assert both(space, rows, {"not": leaf(field="expires", op="within_next_days", value=30)}) == {"b_south", "bare"}


def test_a_group_never_leaves_its_space_and_validation_refuses_foreign_ids(world):
    space, admin, region, north, south, plan_a, plan_b, rows = world
    other = live_space("smart-other", MODULE_KEYS)
    foreign_plan = MembershipPlan.objects.create(makerspace=other, name="F", slug="f", interval="monthly", amount=0)
    with pytest.raises(SmartGroupError):
        validate(leaf(field="plan", op="in", value=[foreign_plan.pk]), space)
    group = SmartGroup.objects.create(makerspace=space, name="mine", definition={"all": []})
    assert not set(smart_group_queryset(group, space).values_list("makerspace_id", flat=True)) - {space.pk}
    with pytest.raises(SmartGroupError):
        smart_group_queryset(group, other)
    assert evaluate(group, rows["bare"], NOW)
    other_user = make_member(other, username="sg-x")
    assert not evaluate(group, MakerspaceMembership.objects.get(makerspace=other, user=other_user), NOW)


@pytest.mark.parametrize("bad", [
    {"field": "nope", "op": "in", "value": [1]}, {"all": {}}, {"any": []}, {"all": [], "not": {}},
    {"field": "age", "op": "gte", "value": "x"}, {"field": "answer", "key": "", "op": "eq", "value": "x"},
    {"field": "joined", "op": "before", "value": "not-a-date"},
])
def test_validation_rejects_malformed_conditions(world, bad):
    with pytest.raises(SmartGroupError):
        validate(bad, world[0])


def test_validation_limits_depth(world):
    node = leaf(field="status", op="in", value=["active"])
    for _ in range(6):
        node = {"not": node}
    with pytest.raises(SmartGroupError):
        validate(node, world[0])
