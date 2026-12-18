"""Committed hostile HTTP with full row/audit fingerprints and actual detail GET."""
import json
from copy import deepcopy

from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework.renderers import JSONRenderer
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser

from apps.audit.models import AuditLog
from tests.census.adapters.d09_crud import assert_json, field_codes, wire
from tests.census.adapters.d09_factory import mounted_path
from tests.census.generated_preparation_census_D11 import extras, mutation_input
from tests.census.generated_preparation_census_D09 import prepare
from tests.census.generated_effects_census_D09 import assert_rows
from tests.census.generated_proofs_census_D11 import model_rows, preflight, prove_gates
from tests.census.generated_source_census_D11 import SourceGap
from tests.census.support_census_D10 import snapshot


class UnboundedJSONDefect(AssertionError):
    """CENSUS-D09-1, raised only by dispatch of an exact deep wire probe."""


def committed():
    assert connection.get_autocommit() and not connection.in_atomic_block, "D09 HTTP needs committed setup (613)"


def warm(world):
    from django.urls import reverse
    committed()
    response = world.clients["browser"].get(reverse("auth-me"))
    assert (response.status_code, response.data.get("code")) == (200, None), response.data
    assert response.data["id"] == world.actor.pk


def prepare_case(operation, hostile, world, transport):
    committed()
    case = prepare(operation, hostile, world, transport)
    preflight(hostile.persistence, case, world)
    committed()
    return case


def expected_input(hostile, case, body):
    plan = hostile.persistence
    actual = mutation_input(plan, body, case.target, case.prepared.serializer.context)
    extra = extras(plan, case.prepared.world, actual)
    if plan.mutation.node.func.attr == "create" and actual.validated_data.keys() & extra.keys():
        raise SourceGap("ORM creation kwargs collide with validated data")
    return {**actual.validated_data, **extra}


def assert_stored(hostile, case, before_rows, before, audits, response, earliest, latest):
    plan = hostile.persistence
    assert (response.status_code, response.data.get("code")) == (plan.status, None), response.data
    assert_json(response)
    pk = assert_rows(plan, case, before_rows, model_rows(plan.model), earliest, latest)
    prior = {row["id"] for row in audits}
    assert list(AuditLog.objects.filter(pk__in=prior).order_by("pk").values()) == audits
    assert list(AuditLog.objects.exclude(pk__in=prior).order_by("pk").values_list(
        "action", "actor_id", "makerspace_id", "target_type", "target_id")) == [
        (plan.action, case.prepared.world.actor.pk, case.prepared.world.space.pk,
         plan.model._meta.label_lower, str(pk))]
    after = snapshot(authenticated_read=True)
    affected = {plan.model._meta.label, AuditLog._meta.label}
    assert {key: value for key, value in after.items() if key not in affected} == {
        key: value for key, value in before.items() if key not in affected}
    row = plan.model._base_manager.get(pk=pk)
    shown = hostile.output(row, context=case.prepared.serializer.context).data
    assert json.loads(response.content) == json.loads(JSONRenderer().render(shown))
    path = mounted_path(hostile.reader, case.prepared.world, bindings={"pk": pk})
    committed()
    cache.clear()
    fetched = case.prepared.world.client.get(path)
    assert (fetched.status_code, fetched.data.get("code")) == (200, None), fetched.data
    assert_json(fetched)
    assert fetched.content == response.content
    assert snapshot(authenticated_read=True) == after


def prove_probe(operation, hostile, world, transport, probe):
    case = prepare_case(operation, hostile, world, transport)
    body = {**deepcopy(case.prepared.body), **deepcopy(probe.change)}
    for name in probe.drop:
        body.pop(name, None)
    cross_field = None
    if probe.errors is None and probe.wire_code is None and probe.refusal is None:
        try:
            case.expected = expected_input(hostile, case, body)
        except ValidationError as error:
            # Round 4: every declared field accepted this value, so the refusal is the serializer's own
            # cross-field rule (validate()/validators). Its get_codes() tree is the declared decoder's
            # outcome, never read from the HTTP response; the wire must refuse identically, writing nothing.
            cross_field = error.get_codes()
            if not cross_field:
                raise SourceGap(f"{operation.key}/{probe.label}: serializer refused without a typed code") from error
    before_rows = model_rows(hostile.persistence.model)
    audits = list(AuditLog.objects.order_by("pk").values())
    before = snapshot(authenticated_read=True)
    raw = probe.raw(case.prepared) if callable(probe.raw) else probe.raw
    committed()
    earliest = timezone.now()
    try:
        response = wire(case.prepared, body if raw is None else raw)
    except RecursionError as error:
        trace, default_parser = error.__traceback__, False
        while trace is not None:
            default_parser |= trace.tb_frame.f_code is JSONParser.parse.__code__
            trace = trace.tb_next
        if not probe.label.startswith("deep:") or not default_parser:
            raise
        assert snapshot(authenticated_read=True) == before
        assert list(AuditLog.objects.order_by("pk").values()) == audits
        raise UnboundedJSONDefect(f"{operation.key}: {probe.label} must return its exact typed response") from error
    latest = timezone.now()
    if probe.refusal is not None:
        assert (response.status_code, response.data.get("code")) == probe.refusal, response.data
    elif cross_field is not None:
        assert response.status_code == 400, response.data
        assert field_codes(response.data) == cross_field
    elif probe.errors is not None or probe.wire_code is not None:
        assert response.status_code == 400, response.data
        if probe.wire_code is not None:
            assert response.data["code"] == probe.wire_code
        else:
            assert field_codes(response.data) == probe.errors
    else:
        assert_stored(hostile, case, before_rows, before, audits, response, earliest, latest)
        return
    assert snapshot(authenticated_read=True) == before
    assert list(AuditLog.objects.order_by("pk").values()) == audits


def prove(operation, hostile, world, transport):
    from tests.census.generated_corpus_census_D09 import corpus

    if getattr(hostile, "family", None) == "service":
        from tests.census.generated_service_http_census_D09 import prove_service
        return prove_service(operation, hostile, world, transport)
    if hostile.persistence.principal.kind != "staff":
        # The seeded world's actor is a staff member: proving an owner/public route with it would credit the
        # wrong principal. A member/outsider world plus denial probes is the next reviewed construction.
        raise SourceGap(f"{operation.key}: {hostile.persistence.principal.kind} principal world and denial probes required")
    warm(world)
    case = prepare_case(operation, hostile, world, transport)
    prove_gates(hostile.persistence, case, world)
    checked = mutation_input(hostile.persistence, case.prepared.body, case.target, case.prepared.serializer.context)
    specs = tuple(corpus(checked, transport=transport, world=world))
    assert specs[0].label == "baseline"
    assert len({probe.label for probe in specs}) == len(specs)
    defects = []
    for probe in specs:
        try:
            prove_probe(operation, hostile, world, transport, probe)
        except UnboundedJSONDefect as error:
            defects.append(str(error))
        except SourceGap as error:
            raise SourceGap(f"{probe.label}: {error}") from error
    if defects:
        raise UnboundedJSONDefect("; ".join(defects))
