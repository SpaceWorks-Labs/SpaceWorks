"""Money and stock commands: a repeated Idempotency-Key books once, and a changed body under it is refused."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.command_retry import REPEAT_HEADER
from apps.machines.models import MachineConsumable, MachineConsumablePool
from apps.payments import cash_handover
from apps.payments.donations.models import Donation
from apps.payments.models_ledger_entries import LedgerEntry
from apps.shop.models import ShopOrder, ShopStockMovement
from tests.l5_local.helpers import setup as money_setup
from tests.l18_local.helpers import client as gift_client, setup as gift_setup
from tests.return_helpers import authenticated_client
from tests.shop.helpers import client as shop_client, line, product, shop_manager, shop_space
from tests.test_machines import _consumption_url, make_machine, make_member, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_api_contract, pytest.mark.area_audit]
CASES = (
    "apps.admin_api.views_machine_consumables.MachineConsumptionLogView:POST",
    "apps.admin_api.views_machine_service_printer.MachineServicePrinterPoolAdjustmentView:POST",
    "apps.payments.donations.views_staff.DonationListView:POST",
    "apps.payments.views_collection_sheet.CashHandoverView:POST",
    "apps.payments.views_ledger.LedgerEntryListView:POST",
    "apps.shop.views_staff_pos.ShopPosSaleView:POST",
)


def send_twice(api, url, body, changed):
    """Send `body` twice and `changed` once under one key; return the three answers."""
    return tuple(api.post(url, payload, format="json", HTTP_IDEMPOTENCY_KEY="d02-once")
                 for payload in (body, body, changed))


def machine_space(slug):
    space = make_space(slug)
    space.enabled_modules = sorted({*space.enabled_modules, "machines", "machine_service"})
    space.save(update_fields=["enabled_modules"])
    return space, authenticated_client(make_member(f"{slug}-manager", space))


def test_machine_use_replays_once_and_refuses_another_quantity():
    space, api = machine_space("d02-use")
    machine = make_machine(space)
    row = MachineConsumable.objects.create(machine=machine, measurement="grams", label="Resin", remaining="100")
    first, again, other = send_twice(api, _consumption_url(machine, row.pk), {"quantity": "20"}, {"quantity": "5"})
    assert (first.status_code, again.status_code) == (200, 200) and first.data == again.data, first.data
    assert REPEAT_HEADER not in first.headers and again.headers[REPEAT_HEADER]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")
    row.refresh_from_db()
    assert row.remaining == Decimal("80.00")


def test_pool_correction_replays_once_and_refuses_another_delta():
    space, api = machine_space("d02-pool")
    pool = MachineConsumablePool.objects.create(makerspace=space, material="PLA", initial_grams="100", remaining_grams="50")
    url = reverse("admin-machine-service-printer-pool-adjustments", args=[pool.pk])
    body = {"quantity_delta": "-10", "reason": "Count"}
    first, again, other = send_twice(api, url, body, {**body, "quantity_delta": "-5"})
    assert (first.status_code, again.status_code) == (200, 200) and first.data == again.data, first.data
    assert REPEAT_HEADER not in first.headers and again.headers[REPEAT_HEADER]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")
    pool.refresh_from_db()
    assert pool.remaining_grams == Decimal("40.00") and pool.adjustments.count() == 1


def test_desk_gift_replays_once_and_refuses_another_donor():
    space, manager, _donor = gift_setup("d02-gift", "charges.enabled", "charges.donations")
    received = (timezone.now() - timedelta(hours=1)).isoformat()
    body = {"amount": "10", "donor_name": "Ravi",
            "settlement": {"method": "cash", "reference": "", "received_at": received}}
    url = f"/api/v1/admin/makerspace/{space.pk}/donations"
    first, again, other = send_twice(gift_client(manager), url, body, {**body, "donor_name": "Asha"})
    assert (first.status_code, again.status_code) == (201, 201) and again.data["id"] == first.data["id"], first.data
    assert again.headers["Idempotency-Replayed"]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_key_reused")
    assert Donation.objects.filter(makerspace=space).count() == 1


def test_cash_handover_replays_once_and_refuses_another_amount():
    space, manager, _ = money_setup("d02-handover", "billing.collection_sheet")
    body = {"collector_id": manager.pk, "amount": "12", "currency": "usd"}
    url = f"/api/v1/admin/makerspace/{space.pk}/billing/cash-handovers"
    first, again, other = send_twice(authenticated_client(manager), url, body, {**body, "amount": "13"})
    assert (first.status_code, again.status_code) == (201, 201) and first.data == again.data, first.data
    assert "Idempotency-Replayed" not in first.headers and again.headers["Idempotency-Replayed"]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")
    assert LedgerEntry.objects.filter(makerspace=space, source_kind=cash_handover.SOURCE_KIND).count() == 1


def test_ledger_entry_replays_once_and_refuses_another_amount():
    space, manager, _ = money_setup("d02-ledger")
    url = f"/api/v1/admin/makerspace/{space.pk}/finance/entries"
    body = {"kind": "expense", "domain": "general", "category": "other_expense", "method": "cash", "amount": "10",
            "currency": "usd", "entry_date": "2026-12-21", "description": "Tape"}
    first, again, other = send_twice(authenticated_client(manager), url, body, {**body, "amount": "11"})
    assert (first.status_code, again.status_code) == (201, 201) and again.data["id"] == first.data["id"], first.data
    assert "Idempotency-Replayed" not in first.headers and again.headers["Idempotency-Replayed"]
    assert (other.status_code, other.data["code"]) == (409, "idempotency_conflict")
    assert LedgerEntry.objects.filter(makerspace=space, source_kind="manual").count() == 1


def test_counter_sale_replays_once_and_refuses_another_reference():
    space = shop_space("d02-pos")
    seller = shop_manager(space)
    _, variant = product(space, seller, stock=2)
    url = f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/"
    body = {"lines": [line(variant)], "method": "cash", "reference": "cash-1"}
    first, again, other = send_twice(shop_client(seller), url, body, {**body, "reference": "cash-2"})
    assert (first.status_code, again.status_code) == (201, 201) and again.data["id"] == first.data["id"], first.data
    assert (other.status_code, other.data["code"]) == (409, "idempotency_key_reused")
    order = ShopOrder.objects.get(makerspace=space)
    assert ShopStockMovement.objects.filter(order=order, kind="sale").count() == 1
