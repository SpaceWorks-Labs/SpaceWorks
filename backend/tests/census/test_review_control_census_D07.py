"""Independent success contracts reject failed/vacuous local controls."""
from types import SimpleNamespace

import pytest
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.views import APIView

from tests.census.assertions_census_D07 import ControlRefused, require_success, rollback_block, success_contract
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter

pytestmark = pytest.mark.area_tenancy


class Result(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField()


class Declared(APIView):
    @extend_schema(responses={201: Result, 400: Result, 409: Result, 500: Result, 503: Result})
    def post(self, request):
        raise AssertionError("Schema inspection must never execute the handler")


def _operation():
    return SimpleNamespace(callback=Declared.as_view(), method="POST", path="/census/control", key="control")


@pytest.mark.parametrize("status,code", [(400, None), (409, "fixture_conflict"), (500, "internal_error"),
                                      (503, "unavailable"), (403, "permission_denied"), (404, "not_found")])
def test_failed_controls_never_supply_an_admitted_status_or_result(status, code):
    operation = _operation()
    assert success_contract(operation) == (201, None, ("id", "name"))
    with pytest.raises(ControlRefused, match="home control failed"):
        require_success(operation, SimpleNamespace(status_code=status, data={"code": code, "id": 7, "name": "local"}))


@pytest.mark.parametrize("data", [None, {}, {"id": 7}, {"code": "invalid", "detail": "failed"}])
def test_success_status_without_the_declared_result_is_a_named_gap(data):
    with pytest.raises(ControlRefused):
        require_success(_operation(), SimpleNamespace(status_code=201, data=data))


def test_exact_declared_success_requires_its_independent_payload_witness():
    response = SimpleNamespace(status_code=201, data={"id": 7, "name": "local"})
    assert require_success(_operation(), response) is response


def test_paginated_control_requires_the_declared_page_and_a_nonempty_local_result():
    from rest_framework.generics import ListAPIView
    from rest_framework.pagination import PageNumberPagination
    class Page(ListAPIView):
        serializer_class = Result
        pagination_class = PageNumberPagination

        @extend_schema(responses={200: Result(many=True)})
        def get(self, request):
            raise AssertionError("Never execute the handler while declaring a contract")
    op = SimpleNamespace(callback=Page.as_view(), method="GET", path="/census/page", key="page")
    assert success_contract(op) == (200, None, ("__nonempty_page__",))
    data = {"count": 1, "next": None, "previous": None, "results": [{"id": 7, "name": "local"}]}
    assert require_success(op, SimpleNamespace(status_code=200, data=data)).data == data
    with pytest.raises(ControlRefused):
        require_success(op, SimpleNamespace(status_code=200, data={**data, "count": 0, "results": []}))


def test_unclassified_role_policy_never_becomes_standing_only_admission():
    from tests.census.adapters.d07_authority import STANDING, policy_for, verdict
    from tests.census.inventory_census_D07 import Operation  # 1290 sweep: exercise resolver-shaped policy input; backend/apps/admin_api/urls_staff.py:64-72
    operation = Operation("/census/control", "unreviewed", "POST", Declared.as_view())  # 1290 sweep: pass the mounted route name to the classifier; backend/apps/admin_api/urls_staff.py:64-72 and backend/tests/census/adapters/d07_authority.py:54-74
    with pytest.raises(UnsupportedAdapter, match="UNCLASSIFIED_ROLE_POLICY"):
        policy_for(operation)
    with pytest.raises(UnsupportedAdapter, match="UNCLASSIFIED_ROLE_POLICY"):
        verdict({(STANDING, frozenset())}, "event_manager", {"manage_events"})


@pytest.mark.django_db
def test_harness_rollback_does_not_exempt_nested_product_transactions_from_preparation_guards():
    from django.db import transaction
    from apps.transaction_guards import in_domain_transaction
    with rollback_block():
        assert in_domain_transaction() is False
        with transaction.atomic():
            assert in_domain_transaction() is True
        assert in_domain_transaction() is False
