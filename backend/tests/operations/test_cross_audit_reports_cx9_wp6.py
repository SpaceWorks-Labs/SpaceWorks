"""R07: independent exact role/outsider contracts, including native tenant binding."""
import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.notifications.test_object_switches_cx11b_p2 import personal_client
from tests.operations.test_report_service_edges_cx6 import reporting  # noqa: F401
from tests.stage4.helpers import bearer_client

pytestmark = [pytest.mark.django_db, pytest.mark.area_reports]

# Expectations are explicit policy, never computed from the implementation's action catalogue.
# catalogue, machine-area report, accountability
ROLE_RESULTS = [
    ("space_manager", (200, 200, 200)), ("inventory_manager", (200, 403, 200)),
    ("machine_manager", (200, 200, 404)), ("event_manager", (200, 404, 404)),
    ("booking_manager", (200, 404, 404)), ("handover", (403, 403, 403)),
    # work_repairs admits the repairs catalogue, never machine/people reports.
    ("technician", (200, 404, 404)), ("shop_manager", (200, 404, 404)),
    ("fundraising", (200, 404, 404)), ("member", (403, 403, 403)),
]

# 593/1069 (1070): with reports on, local staff missing the report action get 403.
REPORTS_ON_ROLE_RESULTS = {
    "machine_manager": (200, 200, 403),
    "event_manager": (200, 403, 403),
    "booking_manager": (200, 403, 403),
    "technician": (200, 403, 403),
    "shop_manager": (200, 403, 403),
    "fundraising": (200, 403, 403),
}


def urls(space):
    return [reverse("report-catalog", args=[space.pk]),
            reverse("analytics-generic", args=[space.pk, "fablab-health"]),
            reverse("accountability-dashboard", args=[space.pk])]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("role,statuses", ROLE_RESULTS)
@pytest.mark.parametrize("installed", [True, False], ids=["reports-on", "reports-off"])
def test_each_builtin_report_action_has_one_exact_result(role, statuses, native, installed):
    space = live_space("wp6-report-role", MODULE_KEYS)
    actor = staff_account(space, "wp6-report-reader", role)
    client = personal_client(actor, space, native) if role == "member" else client_for(actor, space, native)
    # Browser members resolve through action-scoped querysets (no staff standing).
    # Native member grants are refused earlier by the delegated-route policy.
    if role == "member" and not native:
        statuses = (404, 404, 404)
    if installed:
        statuses = REPORTS_ON_ROLE_RESULTS.get(role, statuses)
    else:
        space.enabled_modules.remove("reports")
        space.save(update_fields=["enabled_modules"])
    for url, status in zip(urls(space), statuses):
        cache.clear()
        baseline = AuditLog.objects.count()
        with no_domain_writes():
            response = client.get(url)
        if not installed:
            # 673/675: the fixture gives active staff standing to every role except Member.
            # Handover has that standing, so the reports gate precedes its desk-only refusal.
            if role != "member":
                expected = (404, {
                    "detail": "reports is turned off for this makerspace.",
                    "code": "module_disabled",
                    "module": "reports",
                })
            elif native:
                expected = (403, {
                    "detail": "Native member sessions cannot use delegated authority.",
                    "code": "permission_denied",
                })
            else:
                expected = (404, {"detail": "Not found.", "code": "not_found"})
            assert (response.status_code, response.data) == expected, (role, url)
            assert AuditLog.objects.count() == baseline
            continue
        assert response.status_code == status, (role, url, response.data)
        if status == 403 and installed and role in REPORTS_ON_ROLE_RESULTS:
            assert response.data == {
                "detail": "You do not have permission to perform this action.",
                "code": "permission_denied",
            }
        elif status != 200:
            assert response.data["code"] == ("permission_denied" if status == 403 else "not_found")
        elif url.endswith("/catalog"):
            keys = {row["key"] for row in response.data["results"]}
            if role == "inventory_manager":
                assert {"damaged-lost", "most-lent", "top-borrowers"} <= keys
                assert keys.isdisjoint({"fablab-health", "member-activity", "membership-growth"})
            if role == "technician":
                assert {"repairs-work-orders", "repairs-technician-workload",
                    "repairs-time-by-area", "repairs-parts-used"} <= keys
                assert keys.isdisjoint({"fablab-health", "member-activity", "membership-growth",
                    "damaged-lost", "most-lent", "top-borrowers"})
        elif url.endswith("/accountability"):
            assert response.data == {"repeat_offenders": [], "overdue": [], "restrictions": [],
                "problem_reports": [], "anonymous_accountability": {
                    "damaged": 0, "missing": 0, "total_issues": 0, "total_quantity": 0},
                "truncated": {"repeat_offenders": False, "overdue": False, "problem_reports": False,
                              "restrictions": False}}
        assert AuditLog.objects.count() == baseline


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_outsider_report_refusals_are_invariant_across_reports_switch(native):
    space = live_space("wp6-report-target", MODULE_KEYS)
    away = live_space("wp6-report-foreign", MODULE_KEYS)
    actor = staff_account(away, "wp6-report-outsider", "space_manager")
    client = client_for(actor, away, native)
    for installed in (True, False, True):
        space.enabled_modules = sorted((set(space.enabled_modules) | {"reports"}) if installed
                                       else (set(space.enabled_modules) - {"reports"}))
        space.save(update_fields=["enabled_modules"])
        for url in urls(space):
            cache.clear()
            baseline = AuditLog.objects.count()
            with no_domain_writes():
                response = client.get(url)
            assert (response.status_code, response.data["code"]) == (
                (403, "permission_denied") if native else (404, "not_found"))
            assert AuditLog.objects.count() == baseline


@pytest.mark.parametrize("query,body", [
    ({"limit": 0}, {"limit": "Enter a positive integer."}),
    ({"limit": "💥"}, {"limit": "Enter a positive integer."}),
    ({"start": "2026-02-30"}, {"start": "Use YYYY-MM-DD."}),
    ({"end": "<script>"}, {"end": "Use YYYY-MM-DD."}),
    ({"start": "2026-11-15", "end": "2026-11-14"},
     {"end": "End date must be on or after start date."}),
])
def test_report_bad_parameters_keep_field_keyed_errors_and_seeded_rows(reporting, query, body):
    home, _, actor, _, _ = reporting
    before = list(InventoryProduct.objects.order_by("pk").values())
    audit_count = AuditLog.objects.count()
    url = reverse("analytics-generic", args=[home.pk, "damaged-lost"])
    response = bearer_client(actor).get(url, query)
    assert (response.status_code, response.json()) == (400, body)
    assert list(InventoryProduct.objects.order_by("pk").values()) == before
    assert AuditLog.objects.count() == audit_count


@pytest.mark.parametrize("surface", ["browser", "apple", "android"])
@pytest.mark.parametrize("limit,expected", [(None, 100), (1, 1), (500, 500), (501, 500)])
def test_report_preview_default_maximum_and_saturation_keep_exact_scoped_rows(
        surface, limit, expected, settings, monkeypatch):
    from tests.inventory.test_creator_limit_concurrency_cx7 import callers

    # The public preview contract clamps +1 to 500; it does not reject it.
    # views_report_helpers._positive_int_param and reports._normalized_limit agree.
    space = live_space("wp6-report-boundary", MODULE_KEYS)
    products = InventoryProduct.objects.bulk_create([
        InventoryProduct(makerspace=space, name=f"Boundary {index:03d}",
            total_quantity=4, available_quantity=2, damaged_quantity=1, lost_quantity=1)
        for index in range(501)])
    away = live_space("wp6-report-boundary-foreign", MODULE_KEYS)
    InventoryProduct.objects.create(makerspace=away, name="Foreign sentinel", total_quantity=999,
        available_quantity=999)
    client = callers(space, surface, settings, monkeypatch)[0]
    url = reverse("analytics-generic", args=[space.pk, "damaged-lost"])
    before = AuditLog.objects.count()
    with no_domain_writes():
        response = client.get(url, {} if limit is None else {"limit": limit})
    assert response.status_code == 200, response.data
    assert response.data["typed_rows"] == [
        {"product_id": row.pk, "product_name": row.name, "damaged_quantity": 1,
         "lost_quantity": 1, "total_quantity": 4, "damage_rate_percent": 25.0,
         "loss_rate_percent": 25.0} for row in products[:expected]]
    assert len(response.data["rows"]) == expected + 1
    assert InventoryProduct.objects.filter(makerspace=space).count() == 501
    assert AuditLog.objects.count() == before
