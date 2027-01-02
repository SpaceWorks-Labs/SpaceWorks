"""Controls for the real entry points that failed in the third execution."""
from types import SimpleNamespace

import pytest
from django.db import connection
from rest_framework import serializers

from tests.census.adapters.d07_factory import from_objects, prepare
from tests.census.adapters.d07_models import local_row, selector_models
from tests.census.adapters.d07_inputs import payload
from tests.census.adapters.serializer_factory_D06 import World
from tests.census.inventory_census_D07 import operations
from tests.census.test_objects_census_D07 import object_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy]


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_namespace_bridge_and_dataclass_both_validate_the_same_local_update(object_world, transport):
    from apps.admin_api.views_inventory_products import InventoryDetailView

    op = next(op for op in operations() if op.cls is InventoryDetailView and op.method == "PATCH")
    world = from_objects(object_world.home, object_world.actor,
                         object_world.rows[object_world.home.pk], object_world.clients)
    adapted = SimpleNamespace(path=op.path, method=op.method, cls=op.cls, callback=op.callback,
                              name=op.name, bare_name=op.bare_name, key=op.key)
    actual = prepare(op, world, transport=transport)
    bridged = prepare(adapted, world, transport=transport)
    assert (actual.path, actual.bindings, actual.body) == (bridged.path, bridged.bindings, bridged.body)
    assert bridged.serializer.partial is False
    assert bridged.serializer.is_valid() is True
    assert bridged.serializer.instance.pk == object_world.rows[object_world.home.pk]["inventory.InventoryProduct"].pk


def test_dynamic_model_and_kwarg_selectors_follow_the_concrete_view_class():
    from apps.events.judging.models_definitions import HackathonPrize, JudgingRound
    from apps.events.judging.views_definitions import PrizeDetail, RoundDetail
    from apps.events.judging.views_pairwise import PairwiseNext

    assert selector_models(PrizeDetail.get, "prize_id", PrizeDetail) == frozenset({HackathonPrize})
    assert selector_models(RoundDetail.get, "round_id", RoundDetail) == frozenset({JudgingRound})
    assert selector_models(PairwiseNext.post, "round_id", PairwiseNext) == frozenset({JudgingRound})


def test_registry_track_selection_passes_deferred_database_guards(object_world):
    from apps.machines.models import CertificationGrant

    world = from_objects(object_world.home, object_world.actor,
                         object_world.rows[object_world.home.pk], object_world.clients)
    row = local_row(CertificationGrant, world)
    assert row.membership.track == "community"
    assert row.membership.user_id == object_world.actor.pk
    assert row.membership.makerspace_id == object_world.home.pk
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")


def test_xor_constraints_are_satisfied_without_disabling_model_validation(object_world):
    from apps.machines.models import MachineServiceRequest

    world = from_objects(object_world.home, object_world.actor,
                         object_world.rows[object_world.home.pk], object_world.clients)
    row = local_row(MachineServiceRequest, world)
    row.full_clean()
    assert sum(value is not None for value in (row.bucket_id, row.queue_id)) == 1


def test_operator_sample_uses_the_service_enum_missing_from_serializer_metadata():
    from apps.machines.serializers_actions import AssignOperatorSerializer
    from apps.machines.models import MachineOperator

    body = payload(AssignOperatorSerializer(), World(actor=SimpleNamespace(pk=17)))
    checked = AssignOperatorSerializer(data=body)
    assert checked.is_valid() is True
    assert body == {"user_id": 17, "access_level": MachineOperator.AccessLevel.OPERATE}


def test_time_sampler_preserves_declared_time_validation():
    from tests.census.adapters.d07_inputs import sample
    field = serializers.TimeField()
    assert field.run_validation(sample(field, World(), "start")).isoformat() == "12:00:00"


def test_bodyless_annotation_cannot_hide_a_new_request_body_read():
    from drf_spectacular.utils import extend_schema
    from rest_framework.views import APIView
    from tests.census.adapters.d07_inputs import input_schema
    from tests.census.adapters.d09_schema import schema_view
    from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

    class ChangedAction(APIView):
        @extend_schema(request=None)
        def post(self, request):
            return request.data

    op = SimpleNamespace(callback=ChangedAction.as_view(), method="POST", path="/census-bodyless",
                         key="bodyless-control", name="bodyless-control")
    view, inspector = schema_view(op)
    with pytest.raises(UnsupportedAdapter, match="bodyless annotation now consumes input; review schema"):
        input_schema(op, view, inspector, op.path)


def test_operator_xfail_classifier_refuses_to_mask_unexpected_response_shapes():
    from tests.census.defects_census_D07 import OperatorConcealmentDefect, operator_refusals
    op = SimpleNamespace(bare_name="admin-machine-operator-detail", method="DELETE")
    missing = SimpleNamespace(status_code=404, data={"detail": "missing", "code": "not_found"})
    with pytest.raises(OperatorConcealmentDefect):
        with operator_refusals(op, "user_pk", [SimpleNamespace(status_code=204, data=None), missing]):
            raise AssertionError("exact foreign refusal failed")
    with pytest.raises(AssertionError) as caught:
        with operator_refusals(op, "user_pk", [SimpleNamespace(status_code=500, data={}), missing]):
            raise AssertionError("unexpected response")
    assert type(caught.value) is AssertionError
