"""Exact outsider refusals, generated from the live URL resolver and target registry."""
import ast
import inspect
import json
from pathlib import Path
from functools import lru_cache
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest
from django.db import transaction

from apps.makerspaces.models import Makerspace
from apps.makerspaces.origin_scope_routes import (
    BODY_SCOPED_ROUTES, QUERY_MAKERSPACE_PARAMS, QUERY_SCOPED_ROUTES, request_route_targets,
)
from tests.census.assertions_census_D07 import AuthenticationConcealmentDefect, canonical_auth_refusal
from tests.census.inventory_census_D07 import (
    MISSING, answer, clients_for, kwargs_for, operations, send, staff, url_for,
)
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.census.guard_census_D07 import domain_audit_count, no_domain_writes
from tests.census.oracles_census_D07 import RESTRICTED_PROBE_EXEMPTIONS, foreign_answer, restricted_answer

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.area_auth]
REPORT_TICKET_ROUTES = {
    "platform-tenant-report-download", "report-export-job-download", "report-export-job-download-aggregate",
}
INVALID_REPORT_TICKET = (401, "report_download_ticket_invalid")


def _report_ticket_post(op):
    return op.method == "POST" and op.bare_name in REPORT_TICKET_ROUTES


def _send_probe(client, op, transport, *, tenant, body=None, query=None):
    if not _report_ticket_post(op):
        return send(client, op, tenant=tenant, body=body, query=query)
    from django.core.cache import cache
    from rest_framework.test import APIClient

    from apps.accounts.tokens import SpaceWorksAccessToken
    from apps.operations.report_download_ticket import ReportDownloadToken

    assert body is None and query is None
    path = url_for(op, kwargs_for(op, tenant=tenant))
    raw = client._credentials["HTTP_AUTHORIZATION"].removeprefix("Bearer ")
    cache.clear()
    if transport == "native":
        # A native access token cannot serve as the browser form's ticket.
        return client.post(path, urlencode({"ticket": raw}), content_type="application/x-www-form-urlencoded")
    # Supply the path-bound credential for the actor under test, while exercising
    # the same form transport and live session checks as an attachment download.
    ticket = ReportDownloadToken.for_path(SpaceWorksAccessToken(raw), path)
    headers = {key: value for key, value in client._credentials.items() if key != "HTTP_AUTHORIZATION"}
    return APIClient().post(path, urlencode({"ticket": str(ticket)}),
                            content_type="application/x-www-form-urlencoded", **headers)


@lru_cache(maxsize=1)
def tenant_query_keys():
    # The shared resolver accepts these tenant hints on query-scoped routes.
    # QUERY_MAKERSPACE_PARAMS alone lists only the native member-machine routes.
    tree = ast.parse(inspect.getsource(request_route_targets))
    keys = {value.value for node in ast.walk(tree) if isinstance(node, ast.For)
            and isinstance(node.target, ast.Name) and node.target.id == "key"
            and isinstance(node.iter, (ast.Tuple, ast.List)) for value in node.iter.elts
            if isinstance(value, ast.Constant) and isinstance(value.value, str)}
    assert keys, "Shared tenant hint declaration changed; review the discovery adapter"
    return tuple(sorted(keys))


def candidates():
    for op in operations():
        if not staff(op):
            continue
        if "<int:makerspace_id>" in op.path or "<int:makerspace_pk>" in op.path:
            yield op, "path", "makerspace_id"
        if op.bare_name in BODY_SCOPED_ROUTES and op.method in {"POST", "PUT", "PATCH", "DELETE"}:
            yield op, "body", "makerspace_id"
        keys = set(tenant_query_keys()) if op.bare_name in QUERY_SCOPED_ROUTES else set()
        if op.bare_name in QUERY_MAKERSPACE_PARAMS:
            keys.add(QUERY_MAKERSPACE_PARAMS[op.bare_name])
        for key in sorted(keys):
            yield op, "query", key


def confirmed_browser_cases():
    # Generated only from the executed r1 log's 802 browser XFAIL lines.
    return set(json.loads(Path(__file__).with_name("confirmed_browser_census_D07.json").read_text()))


def parameters():
    from apps.accounts.delegated_routes import PLATFORM_ONLY, route_class
    from tests.census.confirmed_census_D07 import defect_marks
    confirmed = confirmed_browser_cases()
    result = []
    for op, location, key in candidates():
        case_id = f"{op.method}:{op.path}:{location}:{key}"
        for transport in ("browser", "native"):
            marks = defect_marks(case_id + "-" + transport)
            result.append(pytest.param(op, location, key, transport, id=case_id + "-" + transport, marks=marks))
    return result


@pytest.fixture(scope="module")
def world(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock(), transaction.atomic():
        home = live_space("d07-home", MODULE_KEYS)
        away = live_space("d07-away", MODULE_KEYS)
        assert Makerspace.objects.filter(pk=MISSING).exists() is False
        actor = staff_account(home, "d07-manager", "space_manager")
        clients = clients_for(actor, home)
        blocked = {}
        for status in ("restricted", "suspended"):
            person = staff_account(home, "d07-" + status, "space_manager")
            blocked[status] = clients_for(person, home)
            type(person).objects.filter(pk=person.pk).update(access_status=status)
        yield SimpleNamespace(home=home, away=away, actor=actor, clients=clients, blocked=blocked)
        transaction.set_rollback(True)


@pytest.mark.parametrize("op,location,key,transport", parameters())
def test_each_staff_operation_conceals_foreign_and_missing_tenant(op, location, key, transport, world):
    client = world.clients[transport]
    before = domain_audit_count()
    rows = list(Makerspace.objects.filter(pk__in=[world.home.pk, world.away.pk]).order_by("pk").values())
    responses = []
    for tenant in (world.away.pk, MISSING):
        body = {key: tenant} if location == "body" else None
        query = {key: tenant} if location == "query" else None
        with no_domain_writes(route_name=op.bare_name):
            response = _send_probe(client, op, transport, tenant=tenant, body=body, query=query)
        assert domain_audit_count() == before
        assert list(Makerspace.objects.filter(pk__in=[world.home.pk, world.away.pk]).order_by("pk").values()) == rows
        responses.append(response)
    for response in responses:
        with canonical_auth_refusal(response):
            expected = INVALID_REPORT_TICKET if transport == "native" and _report_ticket_post(op) else (
                foreign_answer(op, transport, tenant_slot=True))
            assert answer(response) == expected, (op.key, transport, response.data)
    from tests.census.assertions_census_D07 import (
        identical_native_refusals, native_tenant_path_oracle,
    )
    expected = native_tenant_path_oracle(op, location, transport)
    if expected:
        # Decisions 593/614, FIX-WAVE-K cluster 1: a native staff grant's fixed-tenant mismatch
        # answers "Account context does not match this makerspace."; a missing tenant id answers
        # the very same body (FIX-736/742: no existence oracle). Exact bodies, in order.
        assert [dict(row.data) for row in responses] == expected, (op.key, [row.data for row in responses])
        return
    with identical_native_refusals(responses, transport):
        assert responses[0].data == responses[1].data


@pytest.mark.parametrize("op", [op for op in operations() if staff(op) and op.bare_name not in RESTRICTED_PROBE_EXEMPTIONS], ids=lambda op: op.method + ":" + op.path)
@pytest.mark.parametrize("transport", ["browser", "native"])
@pytest.mark.parametrize("status", ["restricted", "suspended"])
def test_every_staff_operation_refuses_restricted_and_suspended_accounts(op, transport, status, world):
    before = domain_audit_count()
    with no_domain_writes(route_name=op.bare_name):
        response = _send_probe(world.blocked[status][transport], op, transport, tenant=world.home.pk)
    expected = INVALID_REPORT_TICKET if transport == "native" and _report_ticket_post(op) else restricted_answer(op, status)
    assert answer(response) == expected, (op.key, transport, response.data)
    assert domain_audit_count() == before


def test_all_discovered_tenant_locations_receive_transport_parameters():
    from tests.census.confirmed_census_D07 import results
    expected = {(op.key, location, key) for op, location, key in candidates()}
    actual = {(param.values[0].key, *param.values[1:3]) for param in parameters()}
    assert {param.values[3] for param in parameters()} == {"browser", "native"}
    # The recorded r1 provenance is historical and cannot be regenerated; a route the product has since removed is reviewed here.
    # Decision 1129(c): whatsapp-templates PATCH/DELETE declare no method any more (the view is create/list/catalog only).
    retired = {f"{method}:/api/v1/admin/makerspace/<int:makerspace_id>/whatsapp-templates/<int:pk>:path:makerspace_id"
               for method in ("PATCH", "DELETE")}
    retired.add("POST:/api/v1/admin/makerspace/<int:makerspace_id>/whatsapp-templates:path:makerspace_id")
    assert confirmed_browser_cases() - retired <= {f"{op.method}:{op.path}:{location}:{key}" for op, location, key in candidates()}
    assert actual == expected
    live = {f"{op.method}:{op.path}:{location}:{key}-{transport}"
            for op, location, key in candidates() for transport in ("browser", "native")}
    for key in ("browser_tenant_403", "native_tenant_details"):
        assert set(results()[key]) <= live, "Stale r2 tenant defect provenance"
    assert {location for _, location, _ in expected} == {"path", "body", "query"}


def test_complete_claim_and_staff_classification_guards_still_pass():
    from apps.accounts.checks import check_delegated_routes
    from apps.accounts.claim_route_guard import validate_claim_route_matrix
    from apps.accounts.claim_route_inspection import handled_methods
    from apps.accounts.claim_routes import CLAIM_ROUTES

    assert check_delegated_routes() == []
    inspected = validate_claim_route_matrix()
    assert {(route.view_name, method) for route in inspected for method in handled_methods(route)} == set(CLAIM_ROUTES)
