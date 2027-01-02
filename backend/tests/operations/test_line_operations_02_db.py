from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

import pytest
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.admin_api import bulk_import_apply, bulk_import_preview, member_activity
from apps.apiclients.models import ApiClient
from apps.audit.models import AuditLog
from apps.makerspaces.models import MakerspaceMembership
from apps.operations import reports
from apps.operations.models import StocktakeLine, StocktakeSession, StockTransfer
from tests.analytics_l25.grafana_helpers import FakeGrafana, configure, g_space_url
from tests.analytics_l25.helpers import space as analytics_space
from tests.accounts.reauth_helpers import session_token
from tests.makerspaces.l4_helpers import features_on, member, plan
from tests.return_helpers import authenticated_client, make_box, make_issued_request, make_member, make_product, make_space
from tests.return_helpers import make_user

pytestmark = pytest.mark.django_db


def test_unbounded_member_activity_counts_only_timestamped_transitions():
    space = make_space("operations-02-activity")
    former = member("operations-02-former", space)
    former.status = "revoked"
    former.revoked_at = timezone.now()
    former.save(update_fields=["status", "revoked_at"])
    member("operations-02-current", space)
    row, = reports.report_data("member-activity", space.pk)["typed_rows"]
    assert row["revoked_members"] == 1
    assert row["new_members"] == 0


def test_membership_report_runner_narrows_member_names_and_counts():
    from apps.makerspaces.membership_plan_services import create_term
    from apps.makerspaces.membership_renewals import _expire
    from apps.makerspaces.models_member_units import MemberUnit, MembershipUnit, StaffUnitScope

    space = features_on(make_space("operations-02-member-scope"), "insights", "units", "unit_scoped_staff", "plan_rules")
    manager = make_member("operations-02-unit-manager", space)
    staff = MakerspaceMembership.staff_tracks.get(makerspace=space, user=manager)
    unit_a = MemberUnit.objects.create(makerspace=space, name="Unit A", slug="a", code="A", path="/A/")
    unit_b = MemberUnit.objects.create(makerspace=space, name="Unit B", slug="b", code="B", path="/B/")
    # Create and expire both terms before restricting the manager's reach.
    monthly = plan(space)
    own = member("operations-02-own", space)
    foreign = member("operations-02-foreign", space)
    for membership, unit in ((own, unit_a), (foreign, unit_b)):
        MembershipUnit.objects.create(makerspace=space, membership=membership, unit=unit)
        _expire(create_term(manager, membership, monthly, starts_at=timezone.now() - timedelta(days=50)))
    StaffUnitScope.objects.create(makerspace=space, membership=staff, unit=unit_a)

    win_back = reports.report_data("membership-win-back", space.pk, actor=manager)
    assert [row["email"] for row in win_back["typed_rows"]] == [own.user.email]
    breakdown = reports.report_data("membership-breakdown", space.pk, actor=manager)
    assert [row["members"] for row in breakdown["typed_rows"] if row["dimension"] == "plan"] == [1]


def test_top_borrowers_limits_output_and_uses_latest_saved_name():
    from apps.hardware_requests.models import HardwareRequest
    from apps.operations.reports_inventory import build_top_borrowers

    space = make_space("operations-02-borrowers")
    manager = make_member("operations-02-borrower-manager", space)
    product = make_product(space)
    older = make_issued_request(space, manager, [(product, 4)])
    make_issued_request(space, manager, [(product, 1)])
    HardwareRequest.objects.create(makerspace=space, requester=older.requester, requester_username="Latest Label")
    assert build_top_borrowers(space.pk, limit=1) == [
        ["holder", "requests", "items_borrowed"], ["Latest Label", 1, 4],
    ]


def test_machine_schedule_applies_window_before_limit():
    from apps.machines.models import MachineServiceRequest, MachineType, ServiceQueue
    from apps.operations.schedule import _machine_jobs

    space = make_space("operations-02-jobs")
    manager = make_member("operations-02-job-manager", space)
    now = timezone.now()
    old = now - timedelta(days=365)
    machine_type = MachineType.objects.create(makerspace=space, name="Laser", slug="operations-02-laser")
    queue = ServiceQueue.objects.create(makerspace=space, machine_type=machine_type, name="Queue")
    MachineServiceRequest.objects.bulk_create([
        MachineServiceRequest(makerspace=space, queue=queue, requester=manager, title="Historical job",
                              started_at=old, completed_at=old + timedelta(hours=1))
        for _ in range(501)
    ])
    current = MachineServiceRequest.objects.create(makerspace=space, queue=queue, requester=manager, title="Current job",
                                                   started_at=now)
    rows = _machine_jobs(manager, space, now - timedelta(hours=1), now + timedelta(hours=1))
    assert [row["id"] for row in rows] == [current.pk]


def test_stocktake_approval_queue_keeps_default_and_excludes_own_disciplined_count():
    from apps.operations.requests_hub.sources_work import _stocktakes
    from apps.operations.stocktake_discipline import approvable_stocktakes

    space = make_space("operations-02-stocktake-queue")
    manager = make_member("operations-02-stocktake-approver", space)
    default = StocktakeSession.objects.create(makerspace=space, started_by=manager, status="completed")
    StocktakeSession.objects.create(makerspace=space, started_by=manager, status="completed", variance_threshold=1)
    assert list(_stocktakes(manager, space, timezone.now()).values_list("pk", flat=True)) == [default.pk]
    assert approvable_stocktakes(manager, space).count() == 1


def test_stocktake_skips_reboxed_product_and_applies_other_line():
    space = make_space("operations-02-stocktake-apply")
    manager = make_member("operations-02-stocktake-counter", space)
    box = make_box(space)
    moved = make_product(space, "Moved", box=make_box(space))
    valid = make_product(space, "Valid", box=box)
    stocktake = StocktakeSession.objects.create(makerspace=space, container=box, status="approved")
    bad = StocktakeLine.objects.create(stocktake=stocktake, product=moved, container=box,
                                      condition="available", expected_quantity=10, counted_quantity=9, variance_quantity=-1)
    StocktakeLine.objects.create(stocktake=stocktake, product=valid, container=box,
                                condition="available", expected_quantity=10, counted_quantity=8, variance_quantity=-2)
    response = authenticated_client(manager).post(reverse("stocktake-apply-adjustments", args=[stocktake.pk]))
    assert response.status_code == 200, response.data
    assert [(row["line_id"], row["code"]) for row in response.data["skipped_lines"]] == [(bad.pk, "line_invalid")]
    moved.refresh_from_db()
    valid.refresh_from_db()
    assert (moved.available_quantity, valid.available_quantity) == (10, 8)


@pytest.mark.parametrize("cross_space,error_field", [(False, "destination_container_id"), (True, "product_id")])
def test_transfer_refuses_wrong_source_or_no_op_destination(cross_space, error_field):
    space = make_space("operations-02-transfer")
    box = make_box(space)
    product = make_product(space, box=box)
    actor = make_user("operations-02-transfer-root", role=User.Role.SUPERADMIN) if cross_space else make_member(
        "operations-02-transfer-manager", space,
    )
    payload = {"reason": "Move stock", "lines": [{"product_id": product.pk, "quantity": 2}]}
    if cross_space:
        payload.update(source_container_id=make_box(space).pk,
                       destination_makerspace_id=make_space("operations-02-transfer-destination").pk)
    else:
        payload.update(source_container_id=box.pk, destination_container_id=box.pk)
    response = authenticated_client(actor).post(reverse("stock-transfers", args=[space.pk]), payload, format="json")
    assert (response.status_code, response.data[error_field].code) == (400, "invalid")
    assert not StockTransfer.objects.filter(makerspace=space).exists()
    product.refresh_from_db()
    assert product.available_quantity == 10


def test_container_rename_audits_an_update():
    space = make_space("operations-02-containers")
    manager = make_member("operations-02-container-manager", space)
    box = make_box(space)
    response = authenticated_client(manager).patch(reverse("container-detail", args=[box.pk]),
                                                   {"label": "Renamed"}, format="json")
    assert response.status_code == 200, response.data
    entry = AuditLog.objects.get(makerspace=space, target_id=str(box.pk), action__startswith="container.")
    assert entry.action == "container.updated"


def test_grafana_connection_change_clears_token_before_the_next_test():
    space = analytics_space("operations-02-grafana")
    actor = make_member("operations-02-grafana-manager", space)
    configure(space)
    client = authenticated_client(actor)
    response = client.patch(g_space_url("-connection", space), {"grafana_url": "https://new.example.org"}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["token_set"] is False
    service = FakeGrafana()
    with patch("apps.analytics.grafana_client.fetch", service):
        response = client.post(g_space_url("-test", space))
    assert response.status_code == 200, response.data
    assert [(call["path"], call["token"]) for call in service.calls] == [("/api/health", "")]


def test_analytics_write_needs_recent_session_proof():
    space = analytics_space("operations-02-step-up")
    actor = make_member("operations-02-metabase-manager", space)
    client = APIClient()
    client.force_authenticate(actor, token=session_token(actor))
    response = client.post(reverse("admin-makerspace-analytics-login", args=[space.pk]), {}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "recent_reauth_required")


def test_api_client_create_rolls_back_if_the_audit_write_fails():
    space = make_space("operations-02-client")
    actor = make_member("operations-02-client-manager", space)
    client = authenticated_client(actor)
    with patch("apps.admin_api.api_client_views.audit.record", side_effect=RuntimeError("audit unavailable")):
        with pytest.raises(RuntimeError, match="audit unavailable"):
            client.post(reverse("admin-api-clients", args=[space.pk]), {
                "label": "Example", "client_type": "server", "scopes": ["public:read"], "allowed_origins": ["https://example.test"],
            }, format="json")
    assert not ApiClient.objects.filter(makerspace=space).exists()


def test_inventory_import_rejects_unsafe_images_and_overlong_names_before_apply():
    space = make_space("operations-02-inventory-import")
    actor = make_member("operations-02-import-manager", space)
    rows = [
        {"name": "x" * 201, "total_quantity": 1, "available_quantity": 1},
        {"name": "Unsafe", "total_quantity": 1, "available_quantity": 1, "image_key": f"items/{space.pk}/../x.png"},
        {"name": "  Valid  ", "total_quantity": 1, "available_quantity": 1},
    ]
    mapping = {key: key for key in ("name", "total_quantity", "available_quantity", "image_key")}
    preview = bulk_import_preview.preview_import(space, rows, mapping)
    assert [(e["row"], e["code"], set(e["errors"])) for e in preview["errors"]] == [
        (2, "invalid_row", {"name"}), (3, "invalid_row", {"image_key"}),
    ]
    result = bulk_import_apply.apply_import(actor, space, rows, mapping, allow_partial=True)
    assert result["created"] == 1 and result["partial"]
    assert space.products.values_list("name", flat=True).get() == "Valid"


def test_inventory_import_cannot_reuse_another_products_image():
    space = make_space("operations-02-image-owner")
    key = f"items/{space.pk}/{'f' * 32}.png"
    source = make_product(space, "Image owner", image_key=key)
    rows = [{"name": "Duplicate reference", "total_quantity": 1, "available_quantity": 1, "image_key": key}]
    preview = bulk_import_preview.preview_import(space, rows, {})
    assert [(e["row"], e["code"], set(e["errors"])) for e in preview["errors"]] == [
        (2, "invalid_row", {"image_key"}),
    ]
    source.refresh_from_db()
    assert source.image_key == key


def test_inventory_import_returns_a_field_error_for_an_oversized_csv_cell():
    from django.core.files.uploadedfile import SimpleUploadedFile

    space = make_space("operations-02-csv-cell")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "bulk_import"})
    space.save(update_fields=["enabled_modules"])
    manager = make_member("operations-02-csv-manager", space)
    upload = SimpleUploadedFile("items.csv", b"name\n" + b"x" * 200_000, content_type="text/csv")
    response = authenticated_client(manager).post(reverse("inventory-import-preview", args=[space.pk]),
                                                   {"file": upload}, format="multipart")
    assert (response.status_code, response.data["file"].code) == (400, "invalid")


def test_member_360_omits_disabled_areas_and_account_projects():
    space = make_space("operations-02-member360")
    space.enabled_modules = ["membership", "member_accounts"]
    space.enabled_features = []
    space.save(update_fields=["enabled_modules", "enabled_features"])
    viewer = make_member("operations-02-member360-manager", space)
    person = member("operations-02-member360-person", space)
    payload = member_activity.build_member_activity(viewer, space, person.user)
    assert payload["errors"] == []
    blocks = {block["area"]: block for block in payload["areas"]}
    assert not {"bookings", "shop", "events", "machines", "people"} & blocks.keys()
    assert "groupings" not in blocks["membership"] and "projects" not in blocks["membership"]


def test_bulk_import_cleanup_keeps_counts_but_purges_only_expired_terminal_data():
    from apps.admin_api.models import BulkImportJob
    from apps.admin_api.tasks import purge_expired_import_payloads

    space = make_space("operations-02-import-retention")
    actor = make_member("operations-02-retention-manager", space)
    now = timezone.now()
    older, recent = [BulkImportJob.objects.create(
        makerspace=space, actor=actor, mode="preview", status="completed", completed_at=now - timedelta(days=age),
        rows=[{"name": "Imported Item"}], result={"rows": [{"name": "Imported Item"}], "valid": True}, created_count=1,
        upload=f"bulk-imports/{age}.csv",
    ) for age in (31, 29)]
    with patch("apps.admin_api.tasks._delete_import_upload") as storage:
        assert purge_expired_import_payloads()["purged"] == 1
    older.refresh_from_db()
    recent.refresh_from_db()
    assert older.created_count == 1 and older.status == "completed"
    assert older.rows == [] and older.result == {"payload_expired": True, "valid": True} and not older.upload
    assert recent.rows == [{"name": "Imported Item"}] and recent.upload
    assert storage.call_count == 1
    assert AuditLog.objects.get(makerspace=space, action="bulk_import.payload_expired").meta == {"count": 1}


def test_scanner_activity_counts_only_scans_in_the_window():
    from apps.boxes.models import QrCode, QrScanEvent
    from apps.operations.reports_module_health import build_module_operational_health

    space = make_space("operations-02-scanner")
    space.enabled_modules = sorted({*(space.enabled_modules or []), "scanner"})
    space.save(update_fields=["enabled_modules"])
    now = timezone.now()
    actor = make_member("operations-02-scanner-manager", space)
    qr = QrCode.objects.create(makerspace=space, target_type="product", target_id=make_product(space).pk)
    for at in (now - timedelta(days=8), now, now + timedelta(days=8)):
        with patch("django.utils.timezone.now", return_value=at):
            QrScanEvent.objects.create(makerspace=space, qr_code=qr, actor=actor, context="scanner_lookup")
    scanner, = [row for row in build_module_operational_health(
        space.pk, date_range=(now - timedelta(days=1), now + timedelta(days=1)),
    ).records if row["module_key"] == "scanner"]
    assert scanner["activity_count"] == 1 and scanner["last_activity_at"] == now


def test_event_saved_view_patch_enforces_quota_and_owner_limit_is_opt_in(settings):
    from apps.operations.models_saved_views import SavedView
    from tests.parity_0120.e_b5.helpers import world

    space, event, staff = world("operations-02-event-views", "events.saved_views", "events.event_saved_views")
    space.resource_limit_overrides = {"saved_views": 1}
    space.save(update_fields=["resource_limit_overrides"])
    first, second = [SavedView.objects.create(makerspace=space, owner=staff, entity="event_guests", name=name)
                     for name in ("First", "Second")]
    client = authenticated_client(staff)
    url = lambda row: reverse("admin-saved-view-detail", args=[space.pk, row.pk])
    state = {"state": {"event": str(event.pk)}}
    assert client.patch(url(first), state, format="json").status_code == 200
    response = client.patch(url(second), state, format="json")
    assert (response.status_code, response.data["code"]) == (409, "saved_views_quota_reached")
    settings.SAVED_VIEWS_PER_OWNER_LIMIT = 2
    response = client.post(reverse("admin-saved-views", args=[space.pk]),
                           {"name": "Third", "entity": "event_guests", "state": {}}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "limit_reached")


def test_incident_followup_stays_due_until_the_next_local_day():
    from apps.maintenance.incidents.models import Incident, IncidentAction
    from apps.operations.schedule_comp1 import followup_rows
    from tests.comp1.world import world

    space, _, machine, manager, _ = world("operations-02-followup")
    now = datetime(2026, 12, 1, 12, tzinfo=dt_timezone.utc)
    incident = Incident.objects.create(makerspace=space, title="Urgent", area="machines", machine=machine)
    action = IncidentAction.objects.create(incident=incident, description="Recheck", due_date=now.date())
    rows = followup_rows(manager, space, now - timedelta(days=1), now + timedelta(days=1), now)
    assert [(row["id"], row["status"]) for row in rows] == [(action.pk, "due")]


def test_hub_created_filters_use_the_spaces_calendar_day():
    from apps.operations.requests_hub.listing import build_hub
    from apps.operations.requests_hub.sources_work import STOCKTAKE

    space = make_space("operations-02-hub-day")
    space.timezone = "Asia/Kolkata"
    space.save(update_fields=["timezone"])
    manager = make_member("operations-02-hub-manager", space)
    early_local = datetime(2026, 11, 30, 20, 30, tzinfo=dt_timezone.utc)
    next_local = datetime(2026, 12, 1, 18, 30, tzinfo=dt_timezone.utc)
    with patch("django.utils.timezone.now", return_value=early_local):
        first = StocktakeSession.objects.create(makerspace=space, status="completed")
    with patch("django.utils.timezone.now", return_value=next_local):
        StocktakeSession.objects.create(makerspace=space, status="completed")
    results = build_hub(manager, space, [STOCKTAKE], {
        "created_after": "2026-12-01", "created_before": "2026-12-01",
    })
    assert results["errors"] == []
    assert [row["id"] for row in results["results"]] == [str(first.pk)]


def test_oversized_existing_stocktake_schedule_deactivates_without_overflow():
    from apps.operations.models_stocktake_discipline import StocktakeSchedule
    from apps.operations.stocktake_discipline import _advance_schedule

    space = make_space("operations-02-schedule-overflow")
    now = timezone.now()
    row = StocktakeSchedule.objects.create(makerspace=space, name="Old schedule", next_due=now.date(),
                                           interval_days=3_000_000)
    assert _advance_schedule(row, now) == row.next_due
    row.refresh_from_db()
    assert not row.is_active
    assert AuditLog.objects.get(makerspace=space, action="stocktake.schedule_skipped").meta["reason"] == "invalid_schedule_interval"


def test_archived_api_client_create_is_hidden_and_does_not_issue_a_secret():
    space = make_space("operations-02-archived-client")
    actor = make_user("operations-02-platform-client", role=User.Role.SUPERADMIN)
    space.archived_at = timezone.now()
    space.save(update_fields=["archived_at"])
    response = authenticated_client(actor).post(reverse("admin-api-clients", args=[space.pk]), {
        "label": "Hidden", "client_type": "server", "scopes": ["public:read"], "allowed_origins": ["https://example.test"],
    }, format="json")
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert "client_secret" not in response.data
    assert not ApiClient.objects.filter(makerspace=space).exists()
    assert not AuditLog.objects.filter(makerspace=space, action="api_client.created").exists()


def test_space_manager_cannot_reactivate_a_client_with_privileged_scopes():
    space = make_space("operations-02-privileged-client")
    actor = make_member("operations-02-privileged-manager", space)
    row, _ = ApiClient.issue(makerspace=space, label="Privileged", scopes=["legacy:v1"], client_type="server",
                             allowed_origins=["https://example.test"])
    row.is_active = False
    row.save(update_fields=["is_active"])
    response = authenticated_client(actor).patch(reverse("admin-api-client", args=[row.pk]),
                                                  {"is_active": True}, format="json")
    assert (response.status_code, response.data["code"]) == (403, "privileged_api_client")
    row.refresh_from_db()
    assert not row.is_active


def test_in_stock_only_filter_excludes_empty_items_and_validates_archived():
    from apps.admin_api.inventory_filters import apply_inventory_list_filters
    from rest_framework.exceptions import ValidationError

    space = make_space("operations-02-in-stock")
    make_product(space, "Empty", total_quantity=0, available_quantity=0)
    in_stock = make_product(space, "Available")
    assert list(apply_inventory_list_filters(space.products.all(), {"out_of_stock": "false"})) == [in_stock]
    with pytest.raises(ValidationError) as error:
        apply_inventory_list_filters(space.products.all(), {"archived": "maybe"})
    assert (error.value.status_code, error.value.detail["archived"].code) == (400, "invalid")


def test_default_term_chip_compiles_to_a_subquery_and_counts_only_in_force_terms(django_assert_num_queries):
    from apps.admin_api.member_register_filters import term_chip_member_ids
    from apps.makerspaces.membership_plan_services import create_term

    space = features_on(make_space("operations-02-term-chips"), "plan_rules")
    manager = make_member("operations-02-term-manager", space)
    monthly = plan(space)
    current = member("operations-02-current-term", space)
    future = member("operations-02-future-term", space)
    now = timezone.now()
    create_term(manager, current, monthly, starts_at=now - timedelta(days=3))
    create_term(manager, future, monthly, starts_at=now + timedelta(days=3))
    ids = term_chip_member_ids(space, "active", now)
    with django_assert_num_queries(1):
        assert list(MakerspaceMembership.objects.filter(pk__in=ids).values_list("pk", flat=True)) == [current.pk]
