"""The staff "incomplete details" filter and the smart-group `details` condition (decision 10)."""
import pytest
from django.utils import timezone

from apps.admin_api.member_register_filters import PARAMS, apply_member_filters, clean_params
from apps.groupings.models import SmartGroup
from apps.groupings.smart import evaluate, smart_group_queryset
from apps.groupings.smart_schema import SmartGroupError, validate
from apps.makerspaces.models import MakerspaceMembership
from apps.member_answers import completeness, services
from rest_framework.exceptions import ValidationError
from tests.member_answers.helpers import add_member, drop_feature, make_world

pytestmark = [pytest.mark.django_db]


@pytest.fixture
def world():
    space, manager, user, done = make_world("mf-world")
    _, missing = add_member(space, "mf-missing")
    services.save_details(user, done, {"why": "complete"})
    return space, manager, done, missing


def ids(queryset):
    return set(queryset.values_list("pk", flat=True))


def base(space):
    return MakerspaceMembership.objects.filter(makerspace=space)


def test_the_filter_is_part_of_the_one_register_contract():
    assert "details" in PARAMS and clean_params({"details": "incomplete"}) == {"details": "incomplete"}


def test_incomplete_and_complete_partition_the_members(world):
    space, _, done, missing = world
    everyone = ids(base(space))
    incomplete = ids(apply_member_filters(base(space), {"details": "incomplete"}, space))
    complete = ids(apply_member_filters(base(space), {"details": "complete"}, space))
    assert missing.pk in incomplete and done.pk in complete
    assert incomplete | complete == everyone and not incomplete & complete


def test_an_unknown_value_is_ignored_like_the_other_optional_filters(world):
    space, *_ = world
    assert ids(apply_member_filters(base(space), {"details": "banana"}, space)) == ids(base(space))


def test_the_filter_can_only_shrink_an_already_narrowed_set(world):
    space, _, done, missing = world
    narrowed = base(space).filter(pk=done.pk)  # a scoped viewer's set
    assert ids(apply_member_filters(narrowed, {"details": "incomplete"}, space)) == set()
    assert ids(apply_member_filters(narrowed, {"details": "complete"}, space)) == {done.pk}


def test_the_filter_is_inert_while_the_switch_is_off(world):
    space, _, _, missing = world
    drop_feature(space, "membership.member_answers", "membership.details_gate_access")
    assert ids(apply_member_filters(base(space), {"details": "incomplete"}, space)) == ids(base(space))


def test_too_many_members_to_test_is_a_400_asking_to_narrow(world, monkeypatch):
    space, *_ = world
    monkeypatch.setattr(completeness, "MAX_CANDIDATES", 1)
    with pytest.raises(ValidationError) as err:
        apply_member_filters(base(space), {"details": "incomplete"}, space)
    assert "details" in err.value.detail


def group(space, op):
    return SmartGroup(makerspace=space, name="t", definition={"all": [{"field": "details", "op": op}]})


def test_the_smart_group_condition_agrees_between_the_evaluator_and_the_compiler(world):
    space, _, done, missing = world
    now = timezone.now()
    rows = list(base(space).select_related("makerspace"))
    for op, expected in (("incomplete", {missing.pk}), ("complete", ids(base(space)) - {missing.pk})):
        compiled = ids(smart_group_queryset(group(space, op), space, now=now))
        evaluated = {row.pk for row in rows if evaluate(group(space, op), row, now)}
        assert compiled == evaluated == expected, op


def test_the_condition_composes_with_the_built_in_ones_and_not(world):
    space, *_, missing = world
    definition = {"all": [{"field": "status", "op": "in", "value": ["active"]},
                          {"not": {"field": "details", "op": "complete"}}]}
    result = ids(smart_group_queryset(SmartGroup(makerspace=space, name="t", definition=definition), space))
    assert result == {missing.pk}


def test_the_condition_is_validated_and_takes_no_value(world):
    space, *_ = world
    assert validate({"field": "details", "op": "incomplete"}, space) == {"field": "details", "op": "incomplete"}
    with pytest.raises(SmartGroupError):
        validate({"field": "details", "op": "incomplete", "value": 1}, space)
    with pytest.raises(SmartGroupError):
        validate({"field": "details", "op": "sideways"}, space)


def test_a_smart_group_never_matches_a_member_of_another_space(world):
    space, *_ = world
    other_space, _, _, other = make_world("mf-other")
    assert ids(smart_group_queryset(group(space, "incomplete"), space)) & {other.pk} == set()
    assert evaluate(group(space, "incomplete"), other) is False
