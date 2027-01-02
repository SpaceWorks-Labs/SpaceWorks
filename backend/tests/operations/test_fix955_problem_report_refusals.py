"""FIX-955 (REVIEW-DEEPUX 3): one refusal order for problem-report list, resolve and triage (decisions 448/673):
no standing 404, the reports-module 404 before any 403, then standing without EDIT_INVENTORY is 403."""
import pytest

from apps.accounts import rbac
from apps.accounts.tenant_refusal import has_staff_standing
from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, PublicProblemReport, PublicToolLoan
from apps.makerspaces.models import Makerspace
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space, make_user

pytestmark = pytest.mark.django_db

ROUTES = (("get", "problem-reports"), ("post", "problem-reports/{pk}/resolve"), ("post", "problem-reports/{pk}/triage"))


def _call(user, space, method, path, pk):
    url = f"/api/v1/admin/makerspace/{space.pk}/{path.format(pk=pk)}"
    body = {"outcome": "no_issue", "note": "Inspected"} if path.endswith("/triage") else {}
    return getattr(authenticated_client(user), method)(url, body, format="json")


def _report(space):
    requester = make_user(f"{space.slug}-borrower", access_status="active")
    request = HardwareRequest.objects.create(makerspace=space, requester=requester,
        requester_username=requester.username, status="returned")
    loan = PublicToolLoan.objects.create(makerspace=space, request=request, requester=requester,
        target_type="direct", target_id=request.pk, target_label="Drill", source="admin_direct")
    return PublicProblemReport.objects.create(makerspace=space, request=request, requester=requester,
        loan=loan, note="Loose handle")


def _world(slug):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"reports"})
    space.save(update_fields=["enabled_modules"])
    # 217/282: the legacy VIEW_INVENTORY fixture expands to Inventory Manager, including EDIT_INVENTORY.
    reader = staff_account(space, f"{slug}-reader", "event_manager")
    assert has_staff_standing(reader, space.pk)
    assert not rbac.can(reader, rbac.Action.EDIT_INVENTORY, space.pk)
    return space, reader, _report(space)


@pytest.mark.parametrize("method,path", ROUTES)
def test_standing_without_the_action_is_403_when_the_module_is_on(method, path):
    space, reader, report = _world(f"f955-pr-on-{len(path)}")
    audits = AuditLog.objects.filter(makerspace=space).count()
    response = _call(reader, space, method, path, report.pk)
    assert response.status_code == 403 and response.json()["code"] == "permission_denied", response.content
    if method == "post":
        missing = _call(reader, space, method, path, report.pk + 1)
        assert (missing.status_code, missing.json()) == (403, response.json())
    report.refresh_from_db()
    assert (report.resolved_at, report.resolved_by_id, report.outcome, report.triage_note) == (None, None, "", "")
    assert AuditLog.objects.filter(makerspace=space).count() == audits


@pytest.mark.parametrize("method,path", ROUTES)
def test_module_off_is_404_before_the_missing_action_403(method, path):
    space, reader, report = _world(f"f955-pr-off-{len(path)}")
    # fx-a REQ-08: triage is a request-workflow duty, so the gating module is request_workflow, not reports.
    Makerspace.objects.filter(pk=space.pk).update(
        enabled_modules=sorted(set(space.enabled_modules or []) - {"request_workflow"}))
    response = _call(reader, space, method, path, report.pk)
    assert (response.status_code, response.json()["code"]) == (404, "module_disabled")


@pytest.mark.parametrize("method,path", ROUTES)
def test_no_standing_is_404(method, path):
    space, _reader, report = _world(f"f955-pr-none-{len(path)}")
    stranger = make_user(f"f955-stranger-{len(path)}")
    response = _call(stranger, space, method, path, report.pk)
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    if method == "post":
        missing = _call(stranger, space, method, path, report.pk + 1)
        assert (missing.status_code, missing.json()) == (404, response.json())


@pytest.mark.parametrize("method,path", ROUTES[1:])
def test_problem_report_actions_conceal_foreign_and_missing_ids(method, path):
    space, _reader, _report_in_space = _world("f955-pr-home")
    editor = staff_account(space, "f955-pr-editor", "inventory_manager")
    assert rbac.can(editor, rbac.Action.EDIT_INVENTORY, space.pk)
    foreign = _report(make_space("f955-pr-foreign"))
    hidden = _call(editor, space, method, path, foreign.pk)
    missing = _call(editor, space, method, path, foreign.pk + 1)
    # 625/733/1204: scope the report lookup to this space and return one concealed response.
    assert (hidden.status_code, hidden.json()["code"]) == (404, "not_found")
    assert (missing.status_code, missing.json()) == (404, hidden.json())
