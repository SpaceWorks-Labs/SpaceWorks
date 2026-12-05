"""FLOW-STAFF 1.0.0 (decisions 1122/1123, round 3): plans, terms, titles and erasure decisions edited by staff."""

import pytest
from django.urls import reverse

from apps.makerspaces.models import MakerspaceMembership
from tests.accounts.account_factories import make_staff
from tests.admin_api.route_helpers_cx11a_a1 import model, setup
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db
PASSWORD = "Flow staff membership 19!"


def _plan_body(n):
    return {"name": f"FSM plan {n}", "slug": f"fsm-plan-{n}", "interval": "monthly", "amount": "0.000",
            "currency": "inr"}


def _staff_clients(space, *slugs):
    return [client_for(make_staff(space, username=f"fsm3-{slug}", password=PASSWORD, role_slug=slug,
                                  access_status="active"), space, False) for slug in slugs]


def test_plan_and_term_routes_by_state():
    space, actor, client, foreign, (live, gone) = setup(False)
    MakerspaceMembership.objects.filter(pk=gone.pk).update(status="revoked")
    created = client.post(reverse("admin-membership-plans", kwargs={"makerspace_id": space.pk}), _plan_body(1),
                          format="json")
    assert created.status_code == 201, created.data
    plan = created.data["id"]
    detail = reverse("admin-membership-plan-detail", kwargs={"pk": plan})
    archive = reverse("admin-membership-plan-archive", kwargs={"pk": plan})
    terms_live = reverse("admin-membership-terms", kwargs={"pk": live.pk})
    assert client.patch(detail, {"name": "FSM renamed"}, format="json").status_code == 200  # active plan
    opened = client.post(terms_live, {"plan_id": plan}, format="json")
    assert opened.status_code == 201, opened.data  # active membership, active plan
    assert client.post(reverse("admin-membership-terms", kwargs={"pk": gone.pk}), {"plan_id": plan},
                       format="json").status_code == 400  # revoked membership holds no term
    cancel = reverse("admin-membership-term-cancel", kwargs={"pk": opened.data["id"]})
    assert client.post(cancel, format="json").status_code == 200  # active term
    assert client.post(cancel, format="json").status_code == 400  # cancelled term: refused, typed
    assert client.post(archive, format="json").status_code == 200
    assert client.post(archive, format="json").status_code == 200  # archived: idempotent
    assert client.post(terms_live, {"plan_id": plan}, format="json").status_code == 400  # archived plan: no new term
    assert client.patch(detail, {"name": "FSM archived edit"}, format="json").status_code == 200  # archived: editable
    assert client.delete(archive).status_code == 200  # restore
    assert client.delete(archive).status_code == 200  # restored: idempotent
    assert client.post(terms_live, {"plan_id": plan}, format="json").status_code == 201  # restored plan again usable
    assert client.patch(detail, {"is_active": False}, format="json").status_code == 200  # switched off
    assert client.post(terms_live, {"plan_id": plan}, format="json").status_code == 400  # inactive: no new term
    assert client.post(archive, format="json").status_code == 200  # inactive plans archive and restore the same
    assert client.delete(archive).status_code == 200
    assert client.patch(detail, {"is_active": True}, format="json").status_code == 200


def test_plan_and_term_routes_role_families_and_tenancy():
    space, actor, client, foreign, (target, _other) = setup(False)
    plan = client.post(reverse("admin-membership-plans", kwargs={"makerspace_id": space.pk}), _plan_body(2),
                       format="json").data["id"]
    term = client.post(reverse("admin-membership-terms", kwargs={"pk": target.pk}), {"plan_id": plan},
                       format="json").data["id"]
    calls = [
        ("post", reverse("admin-membership-plans", kwargs={"makerspace_id": space.pk}), _plan_body(3)),
        ("patch", reverse("admin-membership-plan-detail", kwargs={"pk": plan}), {"name": "Nope"}),
        ("post", reverse("admin-membership-plan-archive", kwargs={"pk": plan}), {}),
        ("delete", reverse("admin-membership-plan-archive", kwargs={"pk": plan}), None),
        ("post", reverse("admin-membership-terms", kwargs={"pk": target.pk}), {"plan_id": plan}),
        ("post", reverse("admin-membership-term-cancel", kwargs={"pk": term}), {}),
    ]
    for api in _staff_clients(space, "machine_manager", "handover", "inventory_manager"):
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (method, path)
    for method, path, body in calls:
        assert getattr(foreign, method)(path, body, format="json").status_code == 404, (method, path)
    plan_row = model("MembershipPlan").objects.get(pk=plan)
    assert plan_row.name != "Nope" and plan_row.archived_at is None
    assert model("MembershipTerm").objects.get(pk=term).status == "active"


def test_title_routes_by_state():
    space, actor, client, foreign, (target, _other) = setup(False)
    create = client.post(reverse("admin-membership-titles", kwargs={"makerspace_id": space.pk}),
                         {"name": "Treasurer"}, format="json")
    assert create.status_code == 201, create.data
    title = create.data["id"]
    detail = reverse("admin-membership-title-detail", kwargs={"pk": title})
    assign = reverse("admin-membership-title-assignments", kwargs={"pk": target.pk})
    unassign = reverse("admin-membership-title-unassign", kwargs={"pk": target.pk, "title_id": title})
    assert client.patch(detail, {"name": "Chair"}, format="json").status_code == 200  # active title
    assert client.post(assign, {"title_id": title, "primary": True}, format="json").status_code == 200
    assert client.delete(detail).status_code == 200  # archive keeps assignments as history
    assert client.delete(detail).status_code == 200  # archived: idempotent
    assert client.patch(detail, {"name": "Chair emeritus"}, format="json").status_code == 200  # label still editable
    assert client.post(assign, {"title_id": title}, format="json").status_code == 400  # archived: not assignable
    assert client.delete(unassign).status_code == 200
    assert client.delete(unassign).status_code == 200  # nothing left to remove: no-op


def test_title_routes_role_families_and_tenancy():
    space, actor, client, foreign, (target, _other) = setup(False)
    title = client.post(reverse("admin-membership-titles", kwargs={"makerspace_id": space.pk}),
                        {"name": "Mentor"}, format="json").data["id"]
    calls = [
        ("post", reverse("admin-membership-titles", kwargs={"makerspace_id": space.pk}), {"name": "Nope"}),
        ("patch", reverse("admin-membership-title-detail", kwargs={"pk": title}), {"name": "Nope"}),
        ("delete", reverse("admin-membership-title-detail", kwargs={"pk": title}), None),
        ("post", reverse("admin-membership-title-assignments", kwargs={"pk": target.pk}), {"title_id": title}),
        ("delete", reverse("admin-membership-title-unassign", kwargs={"pk": target.pk, "title_id": title}), None),
    ]
    for api in _staff_clients(space, "machine_manager", "handover", "inventory_manager"):
        for method, path, body in calls:
            assert getattr(api, method)(path, body, format="json").status_code == 403, (method, path)
    for method, path, body in calls:
        assert getattr(foreign, method)(path, body, format="json").status_code == 404, (method, path)
    row = model("MembershipTitle").objects.get(pk=title)
    assert row.name == "Mentor" and row.archived_at is None


def test_erasure_decisions_by_request_state_role_families_and_tenancy():
    space, actor, client, foreign, (first, second) = setup(False)
    request_model = model("MembershipErasureRequest")
    pending_approve = request_model.objects.create(makerspace=space, membership=first)
    pending_reject = request_model.objects.create(makerspace=space, membership=second)
    approve = lambda row: reverse("admin-membership-erasure-approve", kwargs={"pk": row.pk})  # noqa: E731
    reject = lambda row: reverse("admin-membership-erasure-reject", kwargs={"pk": row.pk})  # noqa: E731
    for api in _staff_clients(space, "machine_manager", "handover"):
        assert api.post(approve(pending_approve), {"note": "No"}, format="json").status_code == 403
        assert api.post(reject(pending_reject), {"note": "No"}, format="json").status_code == 403
    assert foreign.post(approve(pending_approve), {"note": "No"}, format="json").status_code == 404
    assert foreign.post(reject(pending_reject), {"note": "No"}, format="json").status_code == 404
    pending_approve.refresh_from_db()
    assert pending_approve.status == "requested"
    assert client.post(reject(pending_reject), {}, format="json").status_code == 400  # a reason is required
    assert client.post(reject(pending_reject), {"note": "Records must be kept"}, format="json").status_code == 200
    assert client.post(reject(pending_reject), {"note": "Again"}, format="json").status_code == 400  # decided
    assert client.post(approve(pending_reject), {"note": "Flip"}, format="json").status_code == 400  # decided
    assert client.post(approve(pending_approve), {"note": "Reviewed"}, format="json").status_code == 200
    assert client.post(approve(pending_approve), {"note": "Again"}, format="json").status_code == 400  # decided
