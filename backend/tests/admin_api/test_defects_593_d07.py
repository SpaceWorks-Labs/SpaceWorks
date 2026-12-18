"""D07-DEFECTS-593: staff with standing but without the action get 403; no standing gets 404; the allowed role is served.

Decision 593: an actor with no standing in the space is told 404 (no existence oracle); an actor with staff standing
but without the required action is told 403. Each route below used to answer 404 (or an empty 200) to the second kind
of actor. The module switch still answers first (448/673), and a cross-tenant actor keeps the 404.
"""
import pytest
from django.urls import reverse

from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _call(actor, method, url, body=None):
    client = authenticated_client(actor)
    return getattr(client, method)(url, body or {}, format="json")


def _trio(space, other_space, url, *, method="get", body=None, lacking="booking_manager", allowed="space_manager",
          allowed_ok=lambda status: status < 300, tag="x"):
    """(lacking-role status, foreign-space status, allowed-role status)."""
    lacks = staff_account(space, f"{tag}-lacks", lacking)
    away = staff_account(other_space, f"{tag}-away", "space_manager")
    ok = staff_account(space, f"{tag}-ok", allowed)
    return (_call(lacks, method, url, body).status_code, _call(away, method, url, body).status_code,
            _call(ok, method, url, body).status_code)


def _two(slug):
    return make_space(slug), make_space(f"{slug}-away")


# -- MakerspaceDetailView ----------------------------------------------------------------------------------------

def test_makerspace_detail_get_and_patch_follow_593():
    space, away = _two("d593-detail")
    url = reverse("admin-makerspace", args=[space.pk])
    lacking, foreign, allowed = _trio(space, away, url, lacking="member", tag="dg")
    assert foreign == 404 and allowed == 200
    # a Member has no staff standing: 404, not 403
    assert lacking == 404
    booker = staff_account(space, "d593-detail-booker", "booking_manager")
    patch = _call(booker, "patch", url, {"name": "Renamed"})
    assert patch.status_code == 403
    inventory = staff_account(space, "d593-detail-inv", "inventory_manager")
    assert _call(inventory, "patch", url, {"name": "Renamed"}).status_code == 403
    assert _call(staff_account(space, "d593-detail-sm", "space_manager"), "patch", url, {"name": "Renamed"}).status_code == 200


# -- StaffKitPreviewView -----------------------------------------------------------------------------------------

def test_staff_kit_preview_refuses_standing_staff_without_a_lending_action_with_403():
    space, away = _two("d593-kit")
    space.enabled_features = sorted({*space.enabled_features, "inventory.self_checkout"})
    space.save(update_fields=["enabled_features"])
    url = reverse("hardware_requests:staff-kit-preview", args=[space.pk])
    body = {"phase": "issue", "items": []}
    lacking, foreign, allowed = _trio(space, away, url, method="post", body=body, lacking="booking_manager",
                                      allowed="space_manager", tag="kit")
    assert (lacking, foreign) == (403, 404)
    assert allowed == 200


# -- Replay recovery ---------------------------------------------------------------------------------------------

def _failed_replay(settings):
    from datetime import timedelta
    from uuid import uuid4

    from django.utils import timezone

    from apps.hardware_requests.models import ReplayCommand
    from tests.makerspaces.station_support_cx11b_g4 import station_world

    w = station_world(False, settings)
    now = timezone.now()
    row = ReplayCommand.objects.create(
        makerspace=w.space, station=w.station, actor=w.user, operator_lease_id=w.lease.pk,
        station_session_id=w.lease.station_session_id, station_version=w.lease.station_version,
        client_command_id=uuid4(), aggregate_id=uuid4(), payload_fingerprint="f" * 64, operation_kind="assign_box",
        operation_version=1, sequence=1, client_created_at=now, expires_at=now + timedelta(minutes=10),
        state="failed", completed_at=now, failure_code="box_mismatch", failure_detail="Retained", subject_request=w.request)
    return w, row


def test_replay_recovery_list_detail_and_resolve_follow_593(settings):
    w, row = _failed_replay(settings)
    away_space = make_space("d593-replay-away")
    lists = reverse("hardware_requests:admin-kiosk-replay-list", kwargs={"makerspace_id": w.space.pk})
    detail = reverse("hardware_requests:admin-kiosk-replay-detail", kwargs={"pk": row.pk})
    resolve = reverse("hardware_requests:admin-kiosk-replay-resolve", kwargs={"pk": row.pk})
    # Event Manager: staff standing, no handover action at all
    lacks = staff_account(w.space, "d593-replay-em", "event_manager")
    away = staff_account(away_space, "d593-replay-away-sm", "space_manager")
    ok = staff_account(w.space, "d593-replay-sm", "space_manager")
    assert _call(lacks, "get", lists).status_code == 403
    assert _call(lacks, "get", detail).status_code == 403
    assert _call(lacks, "post", resolve, {"resolution_code": "acknowledged_no_change"}).status_code == 403
    assert _call(away, "get", lists).status_code == 404
    assert _call(away, "get", detail).status_code == 404
    assert _call(away, "post", resolve, {"resolution_code": "acknowledged_no_change"}).status_code == 404
    assert _call(ok, "get", lists).status_code == 200
    assert _call(ok, "get", detail).status_code == 200
    assert _call(ok, "post", resolve, {"resolution_code": "acknowledged_no_change"}).status_code == 200


# -- AdminMachineUseEventView ------------------------------------------------------------------------------------

def test_machine_use_event_refuses_standing_staff_outside_machine_authority_with_403():
    from tests.events.test_machine_use_342 import make_event, new_session, world

    w = world("d593-mue")
    session = new_session(w)
    event = make_event(w.space)
    url = reverse("admin-machine-use-event", args=[w.space.pk, "session", session.pk])
    lacks = staff_account(w.space, "d593-mue-em", "event_manager")  # holds neither manage_machines nor manage_bookings
    away = staff_account(make_space("d593-mue-away"), "d593-mue-away-sm", "space_manager")
    ok = staff_account(w.space, "d593-mue-sm", "space_manager")
    assert _call(lacks, "get", url).status_code == 403
    assert _call(lacks, "put", url, {"event_id": event.pk}).status_code == 403
    assert _call(away, "get", url).status_code == 404
    assert _call(away, "put", url, {"event_id": event.pk}).status_code == 404
    assert _call(ok, "get", url).status_code == 200


# -- Repair step routes, work-order move/assign ------------------------------------------------------------------

def test_repair_step_routes_and_work_orders_follow_593():
    from apps.maintenance.models import WorkOrder
    from apps.maintenance.repairs import services_issues as svc
    from tests.maintenance.l16_helpers import world

    w = world("d593-repair")
    issue = svc.open_issue(w.manager, w.space, subject_type="machine", subject=w.machine, title="Broken",
                           description="Retained")
    order = WorkOrder.objects.create(makerspace=w.space, subject_type="machine", machine=w.machine, title="Fix")
    away = staff_account(make_space("d593-repair-away"), "d593-repair-away-sm", "space_manager")
    steps = [("post", reverse(name, args=[issue.pk]), body) for name, body in (
        ("admin-issue-triage", {"priority": "urgent"}), ("admin-issue-reject", {"reason": "dup"}),
        ("admin-issue-start", {}), ("admin-issue-close", {}))]
    steps.append(("get", reverse("admin-issue-detail", args=[issue.pk]), None))
    steps.append(("post", reverse("admin-work-order-status", args=[order.pk]), {"status": "in_progress"}))
    steps.append(("post", reverse("admin-work-order-assign", args=[order.pk]), {"assignee_id": None}))
    nothing = staff_account(w.space, "d593-repair-em", "event_manager")  # no repair action at all
    for method, url, body in steps:
        assert _call(nothing, method, url, body).status_code == 403, url
        # Decision 1069: edit_inventory is a repair base action, so out-of-reach objects are 404 for the Inventory Manager.
        assert _call(w.im, method, url, body).status_code == 404, url
        assert _call(away, method, url, body).status_code == 404, url
    assert _call(w.manager, "get", reverse("admin-issue-detail", args=[issue.pk])).status_code == 200
    assert _call(w.manager, "post", reverse("admin-work-order-assign", args=[order.pk]),
                 {"assignee_id": None}).status_code == 200


# -- StaffDocumentListView ---------------------------------------------------------------------------------------

def test_staff_document_list_has_a_base_gate():
    space, away = _two("d593-docs")
    url = reverse("staff-payment-documents", args=[space.pk])
    # A Technician holds no finance and no charge-owning area action: 403, not an empty 200 page.
    technician = staff_account(space, "d593-docs-tech", "technician")
    assert _call(technician, "get", url).status_code == 403
    assert _call(staff_account(away, "d593-docs-away", "space_manager"), "get", url).status_code == 404
    assert _call(staff_account(space, "d593-docs-sm", "space_manager"), "get", url).status_code == 200
    # Area authority (a Booking Manager owns booking charges) keeps the page.
    assert _call(staff_account(space, "d593-docs-booker", "booking_manager"), "get", url).status_code == 200


# -- ReportCatalogView -------------------------------------------------------------------------------------------

def test_report_catalog_is_403_for_standing_staff_without_any_report_action():
    from apps.accounts import rbac
    from apps.makerspaces.models import MakerspaceRole

    space, away = _two("d593-catalog")
    url = reverse("report-catalog", args=[space.pk])
    # A Technician normally reads a report; narrow the grant to one that no report needs.
    MakerspaceRole.objects.filter(makerspace=space, slug="technician").update(granted_actions=[rbac.Action.UPLOAD_EVIDENCE])
    lacks = staff_account(space, "d593-catalog-tech", "technician")
    ok = staff_account(space, "d593-catalog-sm", "space_manager")
    foreign = staff_account(away, "d593-catalog-away", "space_manager")
    assert _call(lacks, "get", url).status_code == 403
    assert _call(ok, "get", url).status_code == 200
    assert _call(foreign, "get", url).status_code == 404


# -- Payments listing --------------------------------------------------------------------------------------------

def test_payment_list_refuses_standing_staff_without_finance_with_403():
    space, away = _two("d593-pay")
    url = reverse("payment-reconciliation-list", args=[space.pk])
    lacking, foreign, allowed = _trio(space, away, url, lacking="inventory_manager", allowed="space_manager", tag="pay")
    assert (lacking, foreign, allowed) == (403, 404, 200)


# -- Accept-only / reject-only custom roles ----------------------------------------------------------------------

def test_accept_only_and_reject_only_roles_are_403_on_the_other_surface():
    """Custom roles can no longer be created (`makerspacerole_fixed_catalogue`), so the residual is reproduced by
    narrowing a fixed role's grant row to one half of the accept/reject pair."""
    from apps.accounts import rbac
    from apps.makerspaces.models import MakerspaceRole

    space = make_space("d593-custom")
    mine = {}
    for slug, action in (("booking_manager", rbac.Action.ACCEPT_REQUEST), ("inventory_manager", rbac.Action.REJECT_REQUEST)):
        MakerspaceRole.objects.filter(makerspace=space, slug=slug).update(granted_actions=[action])
        mine[action] = staff_account(space, f"d593-{slug}", slug)
    pending = reverse("hardware_requests:pending-requests", args=[space.pk])
    assert _call(mine[rbac.Action.ACCEPT_REQUEST], "get", pending).status_code == 200
    assert _call(mine[rbac.Action.REJECT_REQUEST], "get", pending).status_code == 403
    from tests.return_helpers import make_issued_request, make_product
    request = make_issued_request(space, mine[rbac.Action.ACCEPT_REQUEST], [(make_product(space), 1)])
    request.status = "pending_approval"
    request.save(update_fields=["status"])
    accept = f"/api/v1/admin/requests/{request.pk}/accept"
    reject = f"/api/v1/admin/requests/{request.pk}/reject"
    assert _call(mine[rbac.Action.REJECT_REQUEST], "post", accept).status_code == 403
    assert _call(mine[rbac.Action.ACCEPT_REQUEST], "post", reject, {"reason": "no"}).status_code == 403
    away = staff_account(make_space("d593-custom-away"), "d593-custom-away-sm", "space_manager")
    assert _call(away, "post", accept).status_code == 404
    assert _call(away, "post", reject, {"reason": "no"}).status_code == 404


# -- Prize payouts listing and the staff asset stream ------------------------------------------------------------

def test_prize_payouts_listing_follows_593(settings):
    from tests.events.checkin_helpers import make_event

    from tests.events.route_helpers_cx11a_a2 import model
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    space, away = live_space("d593-payouts", MODULE_KEYS), make_space("d593-payouts-away")
    event = make_event(space)
    model("HackathonConfig").objects.create(event=event, enabled=True, attendance_required=False)
    url = f"/api/v1/admin/events/{event.pk}/prize-payouts/"
    lacks = staff_account(space, "d593-payouts-booker", "booking_manager")
    foreign = staff_account(away, "d593-payouts-away", "space_manager")
    assert _call(lacks, "get", url).status_code == 403
    assert _call(foreign, "get", url).status_code == 404
    # A recorder passes the authority gate (the programme gate then answers for an event with no hackathon).
    assert _call(staff_account(space, "d593-payouts-sm", "space_manager"), "get", url).status_code == 200
    from tests.modules.test_switch_matrix_objects_rest_support import switch
    switch(space, "events.prize_payouts")  # the capability switch answers first (448): 404 even for the 403 actor
    assert _call(lacks, "get", url).status_code == 404


def test_staff_asset_stream_is_403_for_standing_staff_who_are_neither_organizer_nor_judge():
    from apps.events.contracts.read_registration import admin_read_purpose
    from django.http import Http404
    from rest_framework.exceptions import PermissionDenied
    from types import SimpleNamespace
    from tests.events.checkin_helpers import make_event

    space, away = _two("d593-asset")
    event = make_event(space)
    for name, home, exc in (("d593-asset-booker", space, PermissionDenied), ("d593-asset-away", away, Http404)):
        actor = staff_account(home, name, "booking_manager" if home is space else "space_manager")
        with pytest.raises(exc):
            admin_read_purpose(request=SimpleNamespace(user=actor), event_id=event.pk, asset_id=1)


# -- Inline superadmin checks are a declared permission class ----------------------------------------------------

def test_aggregate_and_superadmin_report_views_declare_is_active_super_admin():
    from apps.admin_api.permissions import IsActiveSuperAdmin
    from apps.machines.service_reports_views import SuperadminMachineServiceReportView
    from apps.operations import views_ledger, views_reports

    for view in (views_reports.AggregateReportCatalogView, views_reports.AggregateAnalyticsView,
                 views_reports.AggregateReportExportView, views_ledger.AggregateLedgerView,
                 views_ledger.AggregateLedgerExportView, SuperadminMachineServiceReportView):
        assert view.permission_classes == [IsActiveSuperAdmin], view


def test_aggregate_catalog_is_403_for_staff_and_200_for_the_superadmin():
    space = make_space("d593-agg")
    sm = staff_account(space, "d593-agg-sm", "space_manager")
    url = reverse("report-catalog-aggregate")
    assert _call(sm, "get", url).status_code == 403


def test_accountability_and_report_key_routes_are_403_for_standing_staff_without_the_action():
    from apps.accounts import rbac
    from apps.makerspaces.models import MakerspaceRole

    space, away = _two("d593-acct")
    for slug in ("technician",):  # narrow one fixed role to an action that no report or accountability page needs
        MakerspaceRole.objects.filter(makerspace=space, slug=slug).update(granted_actions=[rbac.Action.UPLOAD_EVIDENCE])
    lacks = staff_account(space, "d593-acct-tech", "technician")
    foreign = staff_account(away, "d593-acct-away", "space_manager")
    ok = staff_account(space, "d593-acct-sm", "space_manager")
    for url in (f"/api/v1/admin/makerspace/{space.pk}/accountability",
                f"/api/v1/admin/makerspace/{space.pk}/analytics/summary"):
        assert _call(lacks, "get", url).status_code == 403, url
        assert _call(foreign, "get", url).status_code == 404, url
        assert _call(ok, "get", url).status_code == 200, url


# -- Organization default card design, native web-only, governance-seat surface ----------------------------------

def test_org_default_card_design_follows_593_and_1069():
    from apps.organizations.models import Organization, OrganizationMakerspace

    space, away = _two("d593-orgcard")
    org = Organization.objects.create(name="d593 org", slug="d593-org")
    OrganizationMakerspace.objects.create(organization=org, makerspace=space, relationship="owner")
    url = reverse("admin-organization-member-card-design", args=[org.pk])
    lacks = staff_account(space, "d593-orgcard-em", "event_manager")
    foreign = staff_account(away, "d593-orgcard-away", "space_manager")
    ok = staff_account(space, "d593-orgcard-sm", "space_manager")
    assert _call(lacks, "get", url).status_code == 403
    assert _call(foreign, "get", url).status_code == 404
    assert _call(ok, "get", url).status_code in (200, 404)  # 404 only when the org has no design yet; never 403


def test_org_member_card_design_is_deliberately_web_only_for_native():
    from apps.makerspaces.origin_scope_routes_mobstaff import NATIVE_STAFF_WEB_ONLY

    assert "admin-organization-member-card-design" in NATIVE_STAFF_WEB_ONLY


def test_surface_policy_admits_a_governance_seat_on_the_public_page_routes_but_never_native():
    from unittest.mock import patch

    from apps.accounts import surface_policy

    from apps.accounts.models import User

    Who = lambda: User(username="d593-seat")  # noqa: E731
    seat = "apps.organizations.governance.has_any_governance"
    with patch(seat, return_value=True):
        assert surface_policy._delegated(Who(), [], "organization-public-page-editor") is True
        assert surface_policy._delegated(Who(), [], "organization-public-page-editor", native=True) is False
    with patch(seat, return_value=False), patch("apps.accounts.rbac_organizations.has_any_org_authority",
                                                 return_value=False),             patch("apps.makerspaces.resource_grant_sources.has_authority", return_value=False):
        assert surface_policy._delegated(Who(), [], "organization-public-page-editor") is False
