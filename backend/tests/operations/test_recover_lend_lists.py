"""RECOVER-LEND (decision 1217): reporting and saved-list cells CITE-AUDIT left uncovered.

* problem-report-resolve x every catalogue role, and an already-resolved report (idempotent, records nothing).
* report-schedule detail/run-now on a paused (inactive) schedule: editable and deletable, never run.
* saved-view and saved-report-view detail (PATCH/DELETE): a foreign view answers exactly like a missing one, with a
  home control the same route answers with a non-404.
"""
import pytest
from django.urls import reverse

from apps.accounts import rbac
from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest, PublicProblemReport, PublicToolLoan
from apps.makerspaces.role_catalog import ROLE_CATALOG
from apps.makerspaces.module_install import install_module
from apps.operations.models import ReportDelivery, ReportSchedule, SavedView
from tests.admin_api.test_gap_lend2_images_legal import refusal
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.inventory.test_edit_role_matrix_invflows import may_act
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.operations.test_report_schedules import _schedule, fake_storage  # noqa: F401  (autouse storage double)
from tests.return_helpers import authenticated_client, make_member, make_space, make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_reports]
ROLES = [pytest.param(role, id=role.slug) for role in ROLE_CATALOG]
NATIVE = pytest.mark.parametrize("native", [False, True], ids=["web", "native"])


def _report(space, note="Loose handle"):
    requester = make_user(f"rcl-pr-req-{space.slug}", access_status="active")
    request = HardwareRequest.objects.create(makerspace=space, requester=requester,
                                             requester_username=requester.username, status="returned")
    loan = PublicToolLoan.objects.create(makerspace=space, request=request, requester=requester, target_type="direct",
                                         target_id=request.pk, target_label="Drill", source="admin_direct")
    return PublicProblemReport.objects.create(makerspace=space, request=request, requester=requester, loan=loan, note=note)


# ---- problem-report-resolve ------------------------------------------------------------------------------------------
@NATIVE
@pytest.mark.parametrize("role", ROLES)
def test_every_catalogue_role_gets_exactly_its_authority_on_resolving_a_problem_report(role, native):
    space = live_space(f"rcl-pr-{role.slug}"[:40], MODULE_KEYS)
    report = _report(space)
    actor = staff_account(space, f"rcl-pr-actor-{role.slug}"[:40], role.slug)
    client = role_client(actor, space, native, role.slug == "member")
    url = reverse("problem-report-resolve", kwargs={"makerspace_id": space.pk, "pk": report.pk})
    before = snapshot()
    response = client.post(url, {}, format="json")
    report.refresh_from_db()
    if may_act(role, rbac.Action.EDIT_INVENTORY):
        assert response.status_code == 200 and response.data == {"id": report.pk, "resolved": True}, (role.slug, response.data)
        assert (report.resolved_by_id, report.resolved_at is not None) == (actor.pk, True)
        assert AuditLog.objects.filter(action="public_problem.resolved", actor=actor, target_id=str(report.pk)).count() == 1
        return
    assert response.status_code == refusal(role, native), (role.slug, response.data)
    assert snapshot() == before and report.resolved_at is None


def test_resolving_an_already_resolved_report_answers_200_and_records_nothing_more():
    space = live_space("rcl-pr-twice", MODULE_KEYS)
    report = _report(space)
    first = staff_account(space, "rcl-pr-twice-a", "space_manager")
    second = staff_account(space, "rcl-pr-twice-b", "inventory_manager")
    url = reverse("problem-report-resolve", kwargs={"makerspace_id": space.pk, "pk": report.pk})
    assert authenticated_client(first).post(url, {}, format="json").status_code == 200
    report.refresh_from_db()
    resolved_at = report.resolved_at
    audits = AuditLog.objects.filter(action="public_problem.resolved").count()
    again = authenticated_client(second).post(url, {}, format="json")
    assert again.status_code == 200 and again.data == {"id": report.pk, "resolved": True}
    report.refresh_from_db()
    assert (report.resolved_by_id, report.resolved_at) == (first.pk, resolved_at)  # the first resolver keeps the credit
    assert AuditLog.objects.filter(action="public_problem.resolved").count() == audits == 1


# ---- report schedules: a paused schedule ------------------------------------------------------------------------------
def _paused(slug):
    space = make_space(slug)
    manager = make_member(f"{slug}-manager", space)
    schedule = _schedule(space, manager, is_active=False)
    return space, manager, schedule, authenticated_client(manager)


def test_run_now_on_a_paused_schedule_is_a_409_skip_and_creates_no_delivery():
    space, manager, schedule, client = _paused("rcl-sched-run")
    before = ReportSchedule.objects.values().get(pk=schedule.pk)
    response = client.post(reverse("report-schedule-run-now", args=[schedule.pk]))
    assert response.status_code == 409 and response.data["code"] == "report_schedule_skipped"
    assert not ReportDelivery.objects.exists()
    assert ReportSchedule.objects.values().get(pk=schedule.pk) == before


def test_a_paused_schedule_can_be_edited_and_resumed_and_stays_a_schedule_of_its_space():
    space, manager, schedule, client = _paused("rcl-sched-patch")
    url = reverse("report-schedule-detail", args=[schedule.pk])
    audits = AuditLog.objects.count()
    edited = client.patch(url, {"cadence": "monthly"}, format="json")
    assert edited.status_code == 200 and edited.data["cadence"] == "monthly"
    schedule.refresh_from_db()
    assert (schedule.cadence, schedule.is_active, schedule.makerspace_id) == ("monthly", False, space.pk)
    assert [a for a in AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]
            if a != "notification.intent_created"] == ["report_schedule.updated"]
    resumed = client.patch(url, {"is_active": True}, format="json")
    assert resumed.status_code == 200 and resumed.data["is_active"] is True


def test_a_paused_schedule_can_be_deleted_with_one_audit_entry():
    space, manager, schedule, client = _paused("rcl-sched-delete")
    audits = AuditLog.objects.count()
    response = client.delete(reverse("report-schedule-detail", args=[schedule.pk]))
    assert response.status_code == 204 and not ReportSchedule.objects.filter(pk=schedule.pk).exists()
    assert [a for a in AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]
            if a != "notification.intent_created"] == ["report_schedule.deleted"]


# ---- saved views: foreign == missing, home control ------------------------------------------------------------------
def _saved(space, owner, report=False):
    state = {"report_key": "member-retention", "grain": "day", "filters": {}, "columns": ["cohort_month"]} if report else {}
    return SavedView.objects.create(makerspace=space, owner=owner, entity="report" if report else "inventory",
                                    name="Mine", state=state)


@pytest.mark.parametrize("family", ["saved-views", "saved-report-views"])
@pytest.mark.parametrize("method", ["patch", "delete"])
def test_a_foreign_saved_view_answers_exactly_like_a_missing_one_and_home_answers_a_non_404(family, method):
    report = family == "saved-report-views"
    space, other = make_space(f"rcl-{family}-home-{method}"), make_space(f"rcl-{family}-away-{method}")
    for each in (space, other):
        install_module(each, "membership")
    owner = make_member(f"rcl-{family}-owner-{method}", space)
    foreign_owner = make_member(f"rcl-{family}-fowner-{method}", other)
    home, foreign = _saved(space, owner, report), _saved(other, foreign_owner, report)
    name = {"saved-views": "admin-saved-view-detail", "saved-report-views": "saved-report-view-detail"}[family]
    client = authenticated_client(owner)
    body = {"name": "Renamed"} if method == "patch" else None

    def call(space_pk, pk):
        url = reverse(name, args=[space_pk, pk])
        return getattr(client, method)(url, body, format="json") if body else getattr(client, method)(url)

    before = snapshot()
    crossed, through_home, missing = call(other.pk, foreign.pk), call(space.pk, foreign.pk), call(space.pk, foreign.pk + 100000)
    assert crossed.status_code == through_home.status_code == missing.status_code == 404
    assert through_home.data == missing.data
    assert snapshot() == before and SavedView.objects.filter(pk=foreign.pk).exists()
    home_reply = call(space.pk, home.pk)  # the home control: the same route, the caller's own view
    assert home_reply.status_code == (200 if method == "patch" else 204), getattr(home_reply, "data", None)
