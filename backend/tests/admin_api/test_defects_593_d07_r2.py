"""D07-DEFECTS-2 (decisions 593, 1069): standing without the base action is 403; no standing is 404; allowed is 2xx.

Covers the domain-settings GET/PATCH, the email-template list, the audit-log and activity lists (Handover holds no
reader action), and the IsActiveSuperAdmin class on the superadmin-only writes.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIRequestFactory

from apps.accounts.models import User
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import authenticated_client, make_space

pytestmark = pytest.mark.django_db


def _call(actor, method, url, body=None):
    return getattr(authenticated_client(actor), method)(url, body or {}, format="json")


def _world(slug):
    space, away = make_space(slug), make_space(f"{slug}-away")
    return (space, staff_account(space, f"{slug}-handover", "handover"),
            staff_account(away, f"{slug}-away", "space_manager"),
            staff_account(space, f"{slug}-sm", "space_manager"))


def test_domain_settings_get_and_patch_refuse_standing_without_the_action_with_403():
    space, handover, away, manager = _world("d2-domain")
    url = reverse("admin-makerspace-domain-settings", args=[space.pk, "events"])
    for method, body in (("get", None), ("patch", {"features": {}, "settings": {}})):
        assert _call(handover, method, url, body).status_code == 403   # 593: standing, no manage_events
        assert _call(away, method, url, body).status_code == 404       # no standing
    assert _call(manager, "get", url).status_code == 200


def test_email_template_list_refuses_a_role_holding_no_stream_action_with_403():
    space, handover, away, manager = _world("d2-email")
    url = reverse("admin-email-templates", args=[space.pk])
    assert _call(handover, "get", url).status_code == 403
    assert _call(away, "get", url).status_code == 404
    assert _call(manager, "get", url).status_code == 200


def test_audit_log_and_activity_lists_refuse_handover_with_403_and_keep_reader_scope():
    space, handover, away, manager = _world("d2-audit")
    logs = reverse("admin-audit-logs")
    activity = reverse("admin-activity", args=[space.pk])
    assert _call(handover, "get", logs).status_code == 403
    assert _call(handover, "get", activity).status_code == 403
    assert _call(manager, "get", logs).status_code == 200
    assert _call(manager, "get", activity).status_code == 200


def test_superadmin_only_writes_carry_the_active_superadmin_class():
    from apps.accounts.views_pii_access import PiiAccessView
    from apps.admin_api.permissions import IsActiveSuperAdmin
    from apps.admin_api.views_makerspaces import MakerspaceListCreateView
    from apps.admin_api.views_security_settings import SecuritySettingLockView

    def classes(view_cls, method):
        view = view_cls()
        view.request = APIRequestFactory().generic(method, "/")
        return [type(p) for p in view.get_permissions()]

    assert classes(MakerspaceListCreateView, "POST") == [IsActiveSuperAdmin]
    assert IsActiveSuperAdmin not in classes(MakerspaceListCreateView, "GET")
    for method in ("POST", "DELETE"):
        assert classes(PiiAccessView, method) == [IsActiveSuperAdmin]
    assert IsActiveSuperAdmin not in classes(PiiAccessView, "GET")
    assert SecuritySettingLockView.permission_classes == [IsActiveSuperAdmin]


def test_a_space_manager_cannot_reach_the_superadmin_writes():
    space, _handover, _away, manager = _world("d2-super")
    assert _call(manager, "post", reverse("admin-makerspaces"), {"name": "X"}).status_code == 403
    assert _call(manager, "post", reverse("admin-makerspace-pii-access", args=[space.pk]),
                 {"reason": "x" * 20}).status_code == 403
    assert _call(manager, "put", reverse("admin-makerspace-security-lock", args=[space.pk, "k"]), {}).status_code == 403


# -- Lane A additions: procurement, offline refunds, event linked finance (decisions 593, 1069) ---------------------

def test_procurement_item_routes_refuse_a_role_without_a_stream_action_with_403():
    from apps.procurement.models import ToBuyItem
    from tests.procurement.test_mark_bought import space_with
    space = space_with("d2-proc")
    away_space = make_space("d2-proc-away")
    item = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Glue", quantity=4)
    lacking = staff_account(space, "d2-proc-booker", "booking_manager")
    away = staff_account(away_space, "d2-proc-away", "space_manager")
    allowed = staff_account(space, "d2-proc-inv", "inventory_manager")
    routes = [("post", reverse("procurement:to-buy-mark-bought", args=[item.pk])),
              ("post", reverse("procurement:to-buy-move-to-inventory", args=[item.pk])),
              ("post", reverse("procurement:to-buy-move-to-printing", args=[item.pk])),
              ("get", reverse("procurement:to-buy-receipt-list", args=[item.pk])),
              ("post", reverse("procurement:to-buy-receipt-presign", args=[item.pk]))]
    for method, url in routes:
        assert _call(lacking, method, url).status_code == 403, url
        assert _call(away, method, url).status_code == 404, url
    assert _call(allowed, "get", reverse("procurement:to-buy-receipt-list", args=[item.pk])).status_code == 200


def test_offline_refund_routes_refuse_a_role_without_a_money_out_action_with_403():
    from tests.payments.ledger_fixtures_cx11b_g5 import refund_receipt
    space, away_space = make_space("d2-refund"), make_space("d2-refund-away")
    lacking = staff_account(space, "d2-refund-tech", "technician")
    away = staff_account(away_space, "d2-refund-away", "space_manager")
    holder = staff_account(space, "d2-refund-sm", "space_manager")
    body = {"amount": "1.00", "reason": "r", "receipt": refund_receipt()}
    urls = [(reverse("payment-reconciliation-refund-offline", args=[space.pk, 999999]), body),
            (reverse("payment-deposit-release", args=[space.pk, 999999]), body),
            (reverse("payment-refund-amend", args=[space.pk, 999999, 1]), {"receipt": refund_receipt()})]
    for url, payload in urls:
        assert _call(lacking, "post", url, payload).status_code == 403, url
        assert _call(away, "post", url, payload).status_code == 404, url
        assert _call(holder, "post", url, payload).status_code == 404, url  # holds the action; payment is absent


def test_event_linked_finance_refuses_handover_with_403():
    from tests.events.ticketing_helpers import open_event
    from tests.payments.test_event_linked_finance_item08 import _space
    space, away_space = _space("d2-linked"), _space("d2-linked-away")
    event = open_event(space)
    url = reverse("finance-event-linked", args=[space.pk, event.pk])
    assert _call(staff_account(space, "d2-linked-h", "handover"), "get", url).status_code == 403
    assert _call(staff_account(away_space, "d2-linked-a", "space_manager"), "get", url).status_code == 404
    assert _call(staff_account(space, "d2-linked-sm", "space_manager"), "get", url).status_code == 200


# -- Lane B additions: incident register and contextual equipment request (decisions 593, 1069) --------------------

def test_incident_routes_refuse_a_role_with_no_incident_area_action_with_403():
    from apps.maintenance.incidents import services
    from tests.maintenance.test_incident_assignees_0120 import _incident_space
    from tests.machines.certification_helpers import _member
    space, away_space = _incident_space("d2-inc"), _incident_space("d2-inc-away")
    reporter, _ = _member(space, "d2-inc-reporter")
    incident = services.report(reporter, space, title="Slippery floor")
    handover = staff_account(space, "d2-inc-handover", "handover")
    away = staff_account(away_space, "d2-inc-away", "space_manager")
    manager = staff_account(space, "d2-inc-sm", "space_manager")
    urls = [("get", reverse("admin-incident-detail", args=[incident.pk])),
            ("patch", reverse("admin-incident-detail", args=[incident.pk])),
            ("post", reverse("admin-incident-actions", args=[incident.pk])),
            ("get", reverse("admin-incident-assignees", args=[incident.pk]))]
    for method, url in urls:
        assert _call(handover, method, url).status_code == 403, (method, url)
        assert _call(away, method, url).status_code == 404, (method, url)
    assert _call(manager, "get", urls[0][1]).status_code == 200
    assert _call(manager, "get", urls[3][1]).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_contextual_equipment_post_refuses_staff_without_booking_authority_with_403():
    from datetime import timedelta
    from uuid import uuid4
    from django.utils import timezone
    from apps.bookings.models import Booking
    from tests.bookings.staff_grant_helpers import grant_fixture
    from tests.return_helpers import make_product
    space, _manager, _delegate, resource, _grant, borrower = grant_fixture(
        "manage_reservations", slug="d2-contextual")
    space.enabled_features = sorted(set(space.enabled_features or []) | {"loans.enabled"})
    space.save(update_fields=["enabled_features"])
    start = timezone.now() + timedelta(days=1)
    booking = Booking.objects.create(space=resource, member=borrower, name="Borrower", email=borrower.email,
                                     starts_at=start, ends_at=start + timedelta(hours=1))
    url = reverse("hardware_requests:contextual-request-staff", args=[space.pk])
    body = {"operation_id": str(uuid4()), "booking_id": booking.pk, "requested_for": "booking",
            "items": [{"product_id": make_product(space, is_public=True).pk, "quantity": 1}]}
    handover = staff_account(space, "d2-ctx-handover", "handover")
    away = staff_account(make_space("d2-contextual-away"), "d2-ctx-away", "space_manager")
    assert _call(handover, "post", url, body).status_code == 403
    assert _call(away, "post", url, body).status_code == 404
