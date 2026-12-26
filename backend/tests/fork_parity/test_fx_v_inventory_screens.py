"""Backend regressions for the staff inventory and procurement screens."""

import csv
from decimal import Decimal
from importlib import import_module
from io import StringIO
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.loader import MigrationLoader
from django.urls import reverse

from apps.admin_api.models import BulkImportJob
from apps.audit.models import AuditLog
from apps.inventory.models import Category, InventoryProduct
from apps.makerspaces.models import ImportedMember
from apps.operations.reports_ab_procurement import build_procurement_performance as build_item_report
from apps.payments.models import MakerspacePaymentSettings
from apps.payments.models_ledger_entries import LedgerEntry
from apps.procurement.models import ToBuyItem
from apps.procurement.reports import build_procurement_performance as build_cohort_report
from tests.return_helpers import authenticated_client, make_box, make_member, make_product, make_space

pytestmark = pytest.mark.django_db


@pytest.fixture
def staff_space():
    space = make_space("fx-v-inventory")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {
        "staff_admin", "public_inventory", "qr_management", "containers", "bulk_import",
        "member_accounts", "membership",
    })
    space.enabled_features = sorted(set(space.enabled_features or []) | {"inventory.tobuy", "membership.import"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    manager = make_member("fx-v-manager", space)
    return space, manager, authenticated_client(manager)


def _buy(client, item, amount, currency):
    return client.post(
        reverse("procurement:to-buy-mark-bought", args=[item.pk]),
        {"amount": amount, "currency": currency, "method": "cash"}, format="json",
    )


def _csv_rows(response):
    assert response.status_code == 200, response.content
    return list(csv.DictReader(StringIO(response.content.decode("utf-8"))))


def test_to_buy_currency_survives_purchase_export_and_reports(staff_space):
    space, manager, client = staff_space
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": "inr"})
    create_url = reverse("procurement:to-buy-list", args=[space.pk])
    created = client.post(create_url, {
        "name": "Drill bits", "quantity": 3, "estimated_unit_cost": "1250",
    }, format="json")
    assert created.status_code == 201, created.content
    assert created.json()["estimated_currency"] == "inr"
    foreign = ToBuyItem.objects.get(pk=created.json()["id"])
    local = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Solder")

    bought = _buy(client, foreign, "40.01", "usd")
    assert bought.status_code == 200, bought.content
    assert bought.json()["actual_currency"] == "usd"
    foreign.refresh_from_db()
    assert (foreign.actual_currency, foreign.actual_unit_cost) == ("usd", Decimal("13.34"))
    expense = LedgerEntry.objects.get(makerspace=space, source_kind="procurement.to_buy", source_id=str(foreign.pk))
    assert (expense.currency, expense.amount) == ("usd", Decimal("40.01"))
    assert AuditLog.objects.filter(makerspace=space, action="procurement.bought", target_id=str(foreign.pk)).count() == 1
    other_purchase = _buy(client, local, "4000", "inr")
    assert other_purchase.status_code == 200, other_purchase.content
    assert other_purchase.json()["actual_currency"] == "inr"

    export = _csv_rows(client.get(reverse("procurement:to-buy-export", args=[space.pk]), {"status": "all"}))
    assert {row["name"]: (row["estimated_currency"], row["actual_currency"]) for row in export} == {
        "Drill bits": ("inr", "usd"), "Solder": ("", "inr"),
    }
    expected = {"inr": Decimal("4000"), "usd": Decimal("40.01")}
    cohorts = build_cohort_report(space.pk).records
    assert {row["actual_currency"]: row["actual_total"] for row in cohorts} == expected
    rows = build_item_report(space.pk, actor=manager).records
    assert {row["currency"]: row["actual_total"] for row in rows if row["actual_total"] is not None} == expected
    assert [(row["currency"], row["estimated_total"], row["units"]) for row in rows
            if row["estimated_total"] is not None] == [("inr", Decimal("3750"), 0)]
    assert sum(row["items"] for row in rows) == 2
    overview = client.get(reverse("admin-area-overview", args=[space.pk, "tobuy"]), {"status": "received"})
    assert overview.status_code == 200, overview.content
    assert {row["currency"]: Decimal(row["amount"]) for row in overview.json()["totals"]["money"]} == expected


def test_manual_to_buy_costs_capture_currency_when_entered(staff_space):
    space, _, client = staff_space
    settings, _ = MakerspacePaymentSettings.objects.update_or_create(
        makerspace=space, defaults={"default_currency": "inr"},
    )
    created = client.post(reverse("procurement:to-buy-list", args=[space.pk]), {
        "name": "Cable", "actual_unit_cost": "10",
    }, format="json")
    assert created.status_code == 201, created.content
    assert created.json()["actual_currency"] == "inr"
    settings.default_currency = "eur"
    settings.save(update_fields=["default_currency"])
    unpriced = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Solder")
    updated = client.patch(reverse("procurement:to-buy-detail", args=[unpriced.pk]), {
        "actual_unit_cost": "11",
    }, format="json")
    assert updated.status_code == 200, updated.content
    assert updated.json()["actual_currency"] == "eur"
    assert ToBuyItem.objects.get(pk=created.json()["id"]).actual_currency == "inr"


def test_to_buy_backfill_only_uses_currency_proven_by_the_ledger(staff_space):
    space, _, client = staff_space
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": "inr"})
    bought = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Drill", estimated_unit_cost=4000)
    response = _buy(client, bought, "40", "usd")
    assert response.status_code == 200, response.content
    ToBuyItem.objects.filter(pk=bought.pk).update(actual_currency="")
    manual = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="File", actual_unit_cost=100)
    unpriced = ToBuyItem.objects.create(makerspace=space, kind="hardware", name="Hammer")

    migration = import_module("apps.procurement.migrations.0012_cost_currencies")
    registry = MigrationLoader(connection).project_state().apps
    migration.backfill_cost_currencies(registry, SimpleNamespace(connection=connection))

    assert set(ToBuyItem.objects.filter(makerspace=space).values_list("pk", "estimated_currency", "actual_currency")) == {
        (bought.pk, "", "usd"), (manual.pk, "", ""), (unpriced.pk, "", ""),
    }


def test_inventory_patch_rejects_stale_description_after_qr_change(staff_space):
    space, _, client = staff_space
    product = make_product(space, public_self_checkout_enabled=True)
    url = reverse("admin-inventory-detail", args=[product.pk])
    opened = client.get(url)
    assert opened.status_code == 200, opened.content
    concurrent = client.patch(url, {"public_self_checkout_enabled": False}, format="json")
    assert concurrent.status_code == 200, concurrent.content

    payload = {"description": "Updated description", "expected_updated_at": opened.json()["updated_at"]}
    stale = client.patch(url, payload, format="json")
    assert (stale.status_code, stale.json().get("code")) == (409, "stale_inventory_version")
    product.refresh_from_db()
    assert product.description == opened.json()["description"]
    assert product.public_self_checkout_enabled is False

    saved = client.patch(url, {**payload, "expected_updated_at": concurrent.json()["updated_at"]}, format="json")
    assert saved.status_code == 200, saved.content
    assert saved.json()["description"] == payload["description"]
    assert saved.json()["public_self_checkout_enabled"] is False
    assert AuditLog.objects.filter(makerspace=space, action="inventory.updated", target_id=str(product.pk)).count() == 2


def test_container_move_rejects_stale_location_after_deactivation(staff_space):
    space, _, client = staff_space
    container = make_box(space, label="Drill box")
    detail = reverse("container-detail", args=[container.pk])
    move = reverse("container-move", args=[container.pk])
    opened = client.get(detail)
    assert opened.status_code == 200, opened.content
    concurrent = client.patch(detail, {"is_active": False}, format="json")
    assert concurrent.status_code == 200, concurrent.content

    payload = {"location": "Shelf B", "expected_updated_at": opened.json()["updated_at"]}
    stale = client.post(move, payload, format="json")
    assert (stale.status_code, stale.json().get("code")) == (409, "stale_container_version")
    container.refresh_from_db()
    assert container.location == opened.json()["location"]
    assert container.is_active is False

    saved = client.post(move, {**payload, "expected_updated_at": concurrent.json()["updated_at"]}, format="json")
    assert saved.status_code == 200, saved.content
    assert saved.json()["location"] == "Shelf B"
    assert saved.json()["is_active"] is False
    assert AuditLog.objects.filter(makerspace=space, action="container.updated", target_id=str(container.pk)).count() == 2  # no new parent: not a move


def test_inventory_export_filters_match_the_scoped_list(staff_space):
    space, _, client = staff_space
    category = Category.objects.create(makerspace=space, name="Electronics", slug="electronics")
    selected = make_product(space, name="Meter", category=category)
    same_category = make_product(space, name="Probe", category=category)
    make_product(space, name="Drill")
    other = make_space("fx-v-other")
    other_category = Category.objects.create(makerspace=other, name=category.name, slug=category.slug)
    foreign = make_product(other, name=selected.name, category=other_category)
    list_url = reverse("admin-inventory", args=[space.pk])
    export_url = reverse("admin-inventory-export", args=[space.pk])

    for params, expected in (
        ({"category": category.pk}, {"Meter", "Probe"}),
        ({"category": category.pk, "id": selected.pk}, {"Meter"}),
        ({"category": category.pk, "id": foreign.pk}, set()),
        ({"category": other_category.pk, "id": same_category.pk}, set()),
    ):
        listed = client.get(list_url, params)
        assert listed.status_code == 200, listed.content
        exported = _csv_rows(client.get(export_url, params))
        assert exported[-1]["name"] == f"TOTAL ({len(expected)} items)"
        assert {row["name"] for row in listed.json()["results"]} == {row["name"] for row in exported[:-1]} == expected


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252"])
@pytest.mark.parametrize("suffix,delimiter", [("csv", ","), ("tsv", "\t")])
def test_inventory_and_member_import_decode_the_same_encodings(staff_space, encoding, suffix, delimiter):
    space, _, client = staff_space
    name = "10\u00b5F capacitor"
    inventory = delimiter.join(("name", "total_quantity", "available_quantity")) + "\n"
    inventory += delimiter.join((name, "2", "2")) + "\n"
    members = delimiter.join(("Name", "Email")) + "\n"
    members += delimiter.join(("Jos\u00e9", "jose@example.test")) + "\n"

    for route, contents, expected in (
        ("inventory-import-preview", inventory, name),
        ("admin-member-import-preview", members, "Jos\u00e9"),
    ):
        response = client.post(reverse(route, args=[space.pk]), {
            "file": SimpleUploadedFile(f"import.{suffix}", contents.encode(encoding)),
        }, format="multipart")
        assert response.status_code == 200, response.content
        rows = response.json()["rows"]
        assert [(row["action"], row["data"]["name"]) for row in rows] == [("create", expected)]


@pytest.mark.parametrize("route", [
    "inventory-import-preview", "inventory-import-apply", "inventory-import-jobs",
    "admin-member-import-preview", "admin-member-import-apply",
])
def test_undecodable_import_refuses_the_file_without_row_data(staff_space, route):
    space, _, client = staff_space
    data = {"file": SimpleUploadedFile("private.csv", b"Name,Email\nPrivate\x81,private@example.test\n")}
    if route == "inventory-import-jobs":
        data["mode"] = "preview"
    response = client.post(reverse(route, args=[space.pk]), data, format="multipart")
    assert response.status_code == 400, response.content
    assert response.json() == {
        "code": "invalid_file_encoding", "detail": "Save the file as CSV UTF-8 and try again.",
    }
    assert not ImportedMember.objects.filter(makerspace=space).exists()
    assert not BulkImportJob.objects.filter(makerspace=space).exists()
    assert not InventoryProduct.objects.filter(makerspace=space).exists()
