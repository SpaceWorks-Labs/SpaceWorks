"""One success/refusal contract for every source-proven model-write mount."""
from copy import deepcopy

from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework import serializers as s

from apps.accounts import rbac
from apps.audit.models import AuditLog
from tests.census.adapters.d09_crud import field_codes
from tests.census.audit_contract_census_D11 import assert_delta, audit_rows
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.support_census_D10 import snapshot
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch


def refusal_field(checked):
    """A dict fails these exact DRF primitive decoders before field validators.

    No response is used to select the expected code. Custom decoders, JSON and
    relation/document roots need a separate rejection grammar.
    """
    implementations = {s.CharField.to_internal_value, s.IntegerField.to_internal_value,
                       s.FloatField.to_internal_value, s.BooleanField.to_internal_value}
    for name, field in checked.fields.items():
        if (not field.read_only and type(field).to_internal_value in implementations
                and type(field).run_validation is s.Field.run_validation
                and type(field).validate_empty_values is s.Field.validate_empty_values
                and type(field).fail is s.Field.fail):
            return name, "invalid"
    # Preserve the original decoder priority. CharField's known blank-handling
    # override delegates a dict to Field.run_validation (it is neither a blank
    # string nor a str), then its canonical decoder rejects it before validators.
    for name, field in checked.fields.items():
        if (not field.read_only and type(field).to_internal_value is s.CharField.to_internal_value
                and type(field).run_validation is s.CharField.run_validation
                and type(field).validate_empty_values is s.Field.validate_empty_values
                and type(field).fail is s.Field.fail):
            return name, "invalid"
    raise SourceGap(f"{type(checked).__name__}: no primitive field with a proven dict -> invalid decoder")


def model_rows(model):
    return {row[model._meta.pk.attname]: row for row in model._base_manager.order_by("pk").values()}


def stored_values(plan, expected):
    result = {}
    for name, value in expected.items():
        field = plan.model._meta.get_field(name)
        result[field.attname] = getattr(value, "pk", value) if field.is_relation else value
    return result


def preflight(plan, case, world):
    assert all(rbac.can(world.actor, action, world.space.pk) is True for action in plan.actions)
    if plan.family == "model_destroy":
        return None
    poison = refusal_field(case.prepared.serializer)
    # A random/callable business default cannot be predicted by constructing a
    # second object. Do not quietly ignore newly added columns in the projection.
    for field in plan.model._meta.concrete_fields:
        if plan.family == "model_create" and field.attname not in stored_values(plan, case.expected):
            if (field.has_default() and callable(field.default) and field.default not in (dict, list, str, int, float, bool)
                    and not field.primary_key and not getattr(field, "auto_now", False) and not (
                    getattr(field, "auto_now_add", False))):
                raise SourceGap(f"{plan.model._meta.label}.{field.name}: callable default needs an exact value oracle")
    return poison


def prove_gates(plan, case, world):
    for key in plan.gates:
        original = switch(world.space, key)
        try:
            before, audits = snapshot(authenticated_read=True), audit_rows()
            with no_domain_writes():
                response = committed_send(case)
            kind = "feature" if "." in key else "module"
            assert response_pair(response) == (404, kind + "_disabled"), getattr(response, "data", None)
            assert response.data[kind] == key
            assert snapshot(authenticated_read=True) == before
            assert_delta(audits, [])
        finally:
            switch(world.space, key, original=original)


def assert_effect(plan, case, before, after, earliest, latest):
    expected = stored_values(plan, case.expected)
    if plan.family == "model_destroy":
        pk = case.target.pk
        assert pk in before
        assert after == {key: row for key, row in before.items() if key != pk}
        return pk
    if case.target is None:
        added = after.keys() - before.keys()
        assert len(added) == 1 and before.keys() <= after.keys()
        pk = added.pop()
        # Defaults are part of the source contract, including null/empty values.
        default = plan.model()
        baseline = {field.attname: getattr(default, field.attname) for field in plan.model._meta.concrete_fields
                    if not field.primary_key and not getattr(field, "auto_now", False)
                    and not getattr(field, "auto_now_add", False)}
        expected = {**baseline, **expected}
    else:
        pk = case.target.pk
        assert after.keys() == before.keys()
        expected = {**before[pk], **expected}
    actual = after[pk]
    for field in plan.model._meta.concrete_fields:
        if getattr(field, "auto_now", False) or case.target is None and getattr(field, "auto_now_add", False):
            actual_time = actual[field.attname]
            if field.get_internal_type() == "DateField":
                assert earliest.date() <= actual_time <= latest.date()
            else:
                assert earliest <= actual_time <= latest
            expected[field.attname] = actual_time
    expected[plan.model._meta.pk.attname] = pk
    assert actual == expected
    assert {key: row for key, row in after.items() if key != pk} == {
        key: row for key, row in before.items() if key != pk}
    if case.target is not None:
        assert any(actual[key] != before[pk][key] for key in stored_values(plan, case.expected))
    return pk


def committed_send(case):
    # Fixture services and gate toggles must have committed before another
    # connection admits HTTP. Never release a gate lock or disguise an atomic.
    assert connection.get_autocommit() and not connection.in_atomic_block, "D11 HTTP needs committed setup (613)"
    return case.prepared.send()


def prove_refusal(plan, case, poison):
    original_body, original_url = deepcopy(case.prepared.body), case.prepared.url
    try:
        if plan.family == "model_destroy":
            case.prepared.url = case.refusal_url
        else:
            field, code = poison
            case.prepared.body = {**original_body, field: {}}
        cache.clear()
        before, audits = snapshot(authenticated_read=True), audit_rows()
        with no_domain_writes():
            response = committed_send(case)
        assert snapshot(authenticated_read=True) == before
        assert_delta(audits, [])
        if plan.family == "model_destroy":
            assert response_pair(response) == (404, "not_found"), getattr(response, "data", None)
        else:
            assert response_pair(response) == (400, None), getattr(response, "data", None)
            assert field_codes(response.data) == {field: [code]}
    finally:
        case.prepared.body, case.prepared.url = original_body, original_url


def prove(plan, case, world, poison):
    prove_gates(plan, case, world)
    # Refuse against the pristine valid input before a committed create can add
    # uniqueness errors to sibling fields. Credit requires the success below too.
    prove_refusal(plan, case, poison)
    before_rows, audits = model_rows(plan.model), audit_rows()
    before = snapshot(authenticated_read=True)
    earliest = timezone.now()
    cache.clear()
    response = committed_send(case)
    latest = timezone.now()
    assert response_pair(response) == (plan.status, None), getattr(response, "data", None)
    pk = assert_effect(plan, case, before_rows, model_rows(plan.model), earliest, latest)
    assert_delta(audits, [plan.action])
    prior = {row["id"] for row in audits}
    assert list(AuditLog.objects.exclude(pk__in=prior).order_by("pk").values_list(
        "action", "actor_id", "makerspace_id", "target_type", "target_id")) == [
            (plan.action, world.actor.pk, world.space.pk, plan.model._meta.label_lower, str(pk))]
    after = snapshot(authenticated_read=True)
    affected = {plan.model._meta.label, AuditLog._meta.label}
    assert {key: value for key, value in after.items() if key not in affected} == {
        key: value for key, value in before.items() if key not in affected}
