"""unit-scope-wider-3 F2 and S5 (decision 2296): an event's travel budget belongs to the whole space.

Finance staff limited to one unit neither read, create, change nor fund it, and a request they review
does not say how much of it is left. Requests and claims keep the narrowing of `person_scope`.
"""
from types import SimpleNamespace as NS

import pytest
from django.urls import reverse
from rest_framework.response import Response

from apps.accounts import rbac
from apps.event_reimbursements import person_scope, pools, projections, staff_projection, transactions, views_admin
from apps.event_reimbursements.award_models import GrantAward
from apps.event_reimbursements.budget_models import ReimbursementBudgetPool
from apps.event_reimbursements.config_models import ReimbursementProgramme
from tests.admin_api.unit_scope_3_support import ACTOR, SPACE, limits, refused  # noqa: F401
from tests.event_reimbursements import mea_support as S
from tests.unit_scope_helpers import confine, member_of, units

A = rbac.Action
EVENT = NS(pk=5, makerspace_id=SPACE.pk, makerspace=SPACE)
pytestmark = pytest.mark.area_event_reimbursements


@pytest.mark.parametrize("view,method", [("ProgrammeView", "get"), ("ProgrammeView", "post"), ("ProgrammeView", "patch"),
                                         ("CrewPoolView", "post")])
def test_the_budget_routes_need_the_whole_space(view, method, limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(views_admin, "admin_event", lambda *_a, **_k: (EVENT, True))
    monkeypatch.setattr(views_admin, "body", lambda *_a, **_k: {})
    monkeypatch.setattr(views_admin.ReimbursementProgramme, "objects",
                        NS(filter=lambda **_k: NS(first=lambda: None)))
    for name in ("create_or_get", "configure"):
        monkeypatch.setattr(views_admin.programme_workflow, name, lambda **_k: {"created": True})
    monkeypatch.setattr(views_admin.pools, "create_crew_pool", lambda **_k: {})
    call = getattr(getattr(views_admin, view)(), method)
    assert isinstance(call(NS(user=ACTOR), 5), Response)
    limits.narrow = {A.VIEW_FINANCE}
    assert refused(call, NS(user=ACTOR), 5)


def test_the_budget_commands_refuse_too_and_other_finance_steps_stay(limits, monkeypatch):  # noqa: F811
    assert transactions.WHOLE_SPACE_ACTIONS == {"programme.initialize", "programme.configure", "programme.crew_pool"}
    for name in ("is_person", "is_platform"):
        monkeypatch.setattr(transactions, name, lambda actor: True)
    monkeypatch.setattr(transactions, "claim_context", lambda actor: None)
    for name in ("require_active_principal", "require_recent_reauth", "binding", "check_origin"):
        monkeypatch.setattr(transactions, name, lambda *_a, **_k: None)
    ask = lambda **more: transactions.authorize(ACTOR, EVENT, finance=True, request=NS(), **more)
    ask(whole_space=True)
    limits.narrow = {A.VIEW_FINANCE}
    ask()
    assert refused(ask, whole_space=True)


def test_a_limited_reviewer_is_not_told_what_the_event_has_left(limits, monkeypatch):  # noqa: F811
    monkeypatch.setattr(GrantAward, "objects", NS(filter=lambda **_k: NS(select_related=lambda *_a: NS(first=lambda: None))))
    monkeypatch.setattr(pools, "read_pool", lambda *_a: NS(pk=4, version=2, total_minor=900, reserved_minor=100, committed_minor=50))
    monkeypatch.setattr(staff_projection, "request_extras", lambda *_a: {})
    row = NS(pk=1, uuid="u", version=1, state="requested", kind="travel", member_id=9, currency="INR", programme=None,
             estimated_total_minor=10, category_estimates=[], submitted_at=None, reason_code="")
    shown = lambda finance: projections.request_detail(
        row, screening=True, pool_amount=person_scope.sees_pool(ACTOR, EVENT, finance))["budget"]
    assert shown(True) == shown(False) == {"pool_id": 4, "pool_version": 2, "available_minor": 750}
    limits.narrow = {A.VIEW_FINANCE, A.MANAGE_EVENTS}
    assert shown(True) == shown(False) == {"pool_id": 4, "pool_version": 2}


@pytest.mark.django_db(transaction=True)
def test_routes_write_nothing_for_a_limited_lead_and_work_for_the_whole_space(make_world, monkeypatch):
    w, space, client, _objects, url, body = S.build("admin-event-reimbursement-crew-pool", "POST", make_world, monkeypatch)
    programme = reverse("admin-event-reimbursement-programme", kwargs={"pk": w.event.pk})
    requests = reverse("admin-event-reimbursement-request-list", kwargs={"pk": w.event.pk})
    row, pool = ReimbursementProgramme.objects.get(event=w.event), ReimbursementBudgetPool.objects.get(programme__event=w.event)
    patch = S.wire(S.fresh({"policy_revision": row.finance_policy_revision, "pool_id": pool.pk,
        "expected_pool_version": pool.version, "budget_delta_minor": 500, "reason_code": "approved", "settings": {}}, row.version))
    create = S.wire(S.fresh({"currency": "INR", "initial_total_minor": 100, "initial_settings": {}}, 0))
    assert all("available_minor" in item["budget"] for item in client.get(requests).data["results"])
    inside, _outside = units(space)
    # Units belong to the membership module; with it off no unit limit applies.
    space.enabled_modules = sorted({*space.enabled_modules, "membership"})
    space.save(update_fields=["enabled_modules"])
    limit = confine(space, w.manager, inside)
    member_of(space, "budget-near", inside)
    answer = client.get(programme)
    assert answer.status_code == 403 and answer.json()["code"] == "unit_scope_forbids" and "pools" not in answer.json()
    for target, sent, method in ((programme, create, "POST"), (programme, patch, "PATCH"), (url, body, "POST")):
        S.refused(client, target, sent, (403, "unit_scope_forbids"), method=method)
    listing = client.get(requests)
    assert listing.status_code == 200
    assert not any("available_minor" in item["budget"] for item in listing.data["results"])
    limit.delete()
    assert client.get(programme).data["pools"]
    S.accepted(client, programme, patch, 200, method="PATCH")
    S.accepted(client, url, body, 201)
