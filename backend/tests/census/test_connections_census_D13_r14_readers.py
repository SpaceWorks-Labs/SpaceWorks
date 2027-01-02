"""Round 14: direct readers (payments gates, public projections, machine resolvers...) read their switch both ways."""
import hashlib

import pytest
from django.db import connection

from apps.makerspaces.models import Makerspace
from tests.census.r14_cases_census_D13 import all_cases, case_keys
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import upstream_switch, world

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


@pytest.mark.parametrize('name,key', case_keys())
def test_direct_reader_reads_its_switch_both_ways(name, key):
    """The real reader runs for a tenant holding what it needs, on/off/restored, and answers its documented contract."""
    assert connection.get_autocommit()
    case = all_cases()[name]
    capability = key.startswith('feature:')
    slug = 'd13-r14-' + hashlib.sha1(f'{name}|{key}'.encode()).hexdigest()[:12]
    space = world(slug, set(case.modules) | (set() if capability else {key}),
                  features=set(case.features) | ({key.removeprefix('feature:')} if capability else set()))
    Makerspace.objects.filter(pk=space.pk).update(public_site_enabled=True)
    space.refresh_from_db()
    if case.seed:
        case.seed(space)
    on = case.expect(key, True)
    off = on if upstream_switch(key)[0] == 'none' else case.expect(key, False)
    off_only = ()
    if name == 'r25a_contact_code':
        import inspect
        from apps.hardware_requests.public_contact_views import RequestContactCodeView

        source, first_line = inspect.getsourcelines(RequestContactCodeView.post)
        offsets = [index for index, line in enumerate(source)
                   if line.strip() == 'require_feature(makerspace, "loans.enabled")']
        assert len(offsets) == 1
        off_only = ((case.reader[0], first_line + offsets[0]),)
    reader_cycle(space, key, lambda: case.call(space, key), expected_on=on, expected_off=off,
                 readers={case.reader}, off_only=off_only)


@pytest.mark.parametrize('upstream,off', [
    ('request_workflow', (404, 'module_disabled', 'request_workflow')),
    ('feature:inventory.self_checkout', (404, 'feature_disabled', 'inventory.self_checkout')),
])
def test_problem_report_queue_reads_lending_switches_without_reports(upstream, off):
    from apps.hardware_requests.models import PublicProblemReport
    from apps.makerspaces.platform import module_enabled
    from tests.modules.switch_matrix_helpers import probe

    space = world('d13-problem-report-queue', {'request_workflow'}, features={'inventory.self_checkout'})
    assert module_enabled(space, 'reports') is False
    path = f'/api/v1/admin/makerspace/{space.pk}/problem-reports'
    reader_cycle(space, upstream, lambda: probe(space._d13_settings_client, 'GET', path),
                 expected_on=(200, None, None), expected_off=off,
                 readers={('apps/operations/views_problem_reports.py', '_require_problem_reporting')},
                 retained=(PublicProblemReport.objects.filter(makerspace=space),))


def test_tool_return_reads_switch_and_only_refuses_without_a_loan(monkeypatch):
    from django.urls import reverse
    from rest_framework.test import APIClient
    from tests.census.links_census_D13 import gate_sites
    from tests.census.read_sites_census_D13 import observed
    from tests.hardware_requests.handout_support_cx11b_g4 import handout_world
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    from tests.operations.route_support_cx11b_g4 import response_pair, send
    from apps.boxes.models import QrCode
    from apps.hardware_requests.self_checkout_workflow import checkout_tool

    key = 'feature:inventory.self_checkout'
    space, client, actor, product, issue, returned = handout_world(False, monkeypatch)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=product.pk)
    checkout_tool(space, actor, qr.payload, evidence_id=issue.pk)
    url = reverse("hardware_requests:public-tool-return", kwargs={"makerspace_slug": space.slug})
    path = "apps/hardware_requests/self_checkout_views.py"
    required = {(p, line, key) for (_, upstream), sites in gate_sites().items() if upstream == key
                for p, name, line in sites if (p, name) == (path, "_require_return_access")}
    assert len(required) == 2

    switch(space, "inventory.self_checkout")
    body = {"payload": qr.payload, "evidence_id": returned.pk, "remark": "Complete"}
    refused, trace = observed(lambda: send(APIClient(), "POST", url, body))
    assert response_pair(refused) == (404, "feature_disabled")
    assert refused.data["feature"] == "inventory.self_checkout"
    assert required <= trace.switches
    response, trace = observed(lambda: send(client, "POST", url, body))
    assert response_pair(response) == (200, None)
    assert len(required & trace.switches) == 1  # The outstanding loan bypasses the last guard.


def test_desk_print_batch_reads_locked_feature_and_records_once():
    from uuid import uuid4
    from django.urls import reverse
    from apps.audit.models import AuditLog
    from tests.accounts.account_factories import make_staff
    from tests.census.links_census_D13 import gate_sites
    from tests.census.r22_support_census_D13 import MEMBERSHIP
    from tests.census.r25_e_misc_census_D13 import seed_member_card
    from tests.census.read_sites_census_D13 import observed
    from tests.census.switches_census_D13 import set_feature
    from tests.modules.switch_matrix_object_helpers import client_for, response_pair

    feature = "membership.card_desk_print"
    key = "feature:" + feature
    space = world("d13-desk-print-record", set(MEMBERSHIP), features={feature})
    seed_member_card(space)
    card = space._d13_r25e_card
    manager = make_staff(space, username="d13-desk-print-manager")
    client = client_for(manager, space, False)
    url = reverse("admin-member-card-print-face", args=[card.pk])
    body = {"operation_id": str(uuid4()), "card_ids": [card.pk]}
    required = {(p, line, key) for (_, upstream), sites in gate_sites().items() if upstream == key
                for p, name, line in sites if name == "DeskPrintRecordMixin.post"}
    assert len(required) == 1
    logs = AuditLog.objects.filter(makerspace=space, action="member_card.printed", target_id=str(card.pk))
    for allowed in (True, False, True):
        set_feature(space, feature, on=allowed)
        response, trace = observed(lambda: client.post(
            url, body, format="json", HTTP_X_MAKERSPACE_ID=str(space.pk),
        ))
        assert response_pair(response) == ((204, None) if allowed else (404, "not_found"))
        assert (required <= trace.switches) is allowed
        assert logs.count() == 1
