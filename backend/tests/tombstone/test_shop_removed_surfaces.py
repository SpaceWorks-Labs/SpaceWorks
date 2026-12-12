"""Shop runtime surfaces are withdrawn while shop records and the core ledger stay readable."""

from decimal import Decimal

import pytest
import yaml
from django.conf import settings
from django.contrib import admin
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient

from apps.admin_api.serializers_makerspace_aux import MakerspaceSwitcherSerializer
from apps.makerspaces.platform import available_modules
from apps.operations.management.commands.run_scheduled_tasks import SCHEDULED_TASKS
from apps.payments.models import Payment
from apps.separability.registry import pii_fields_for, purge_plan_for, runtime_active
from apps.separability.tombstones import unavailable_apps
from apps.shop import purge
from apps.shop.models import ShopOrder, ShopProduct
from config.unfold import UNFOLD
from tests.return_helpers import make_space, make_user

pytestmark = pytest.mark.django_db


def test_shop_is_unavailable_even_when_installed_for_a_space():
    assert runtime_active("shop") is False
    assert "shop" in unavailable_apps()

    space = make_space("tombstoned-shop")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"shop"})
    space.save(update_fields=["enabled_modules"])
    space.refresh_from_db()

    assert "shop" in space.enabled_modules
    assert "shop" not in available_modules(space)
    data = MakerspaceSwitcherSerializer(space).data
    assert "shop" not in data["enabled_modules"]
    assert "shop" in data["unavailable_apps"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/admin/makerspaces/1/shop/settings/",
        "/api/v1/admin/makerspaces/1/shop/products/",
        "/api/v1/admin/shop/products/2/",
        "/api/v1/admin/shop/products/2/image/",
        "/api/v1/admin/shop/variants/2/",
        "/api/v1/admin/shop/variants/2/stock/",
        "/api/v1/admin/makerspaces/1/shop/movements/",
        "/api/v1/admin/makerspaces/1/shop/event-offers/",
        "/api/v1/admin/makerspaces/1/shop/event-offers/2/",
        "/api/v1/admin/makerspaces/1/shop/orders/",
        "/api/v1/admin/shop/orders/2/",
        "/api/v1/admin/shop/orders/2/ready/",
        "/api/v1/admin/shop/orders/2/move-pickup-to-space/",
        "/api/v1/admin/shop/orders/2/collect/",
        "/api/v1/admin/shop/orders/2/take-payment/",
        "/api/v1/admin/shop/orders/2/cancel/",
        "/api/v1/admin/shop/orders/2/returns/",
        "/api/v1/admin/shop/orders/2/receipt/",
        "/api/v1/admin/makerspaces/1/shop/pos/quote/",
        "/api/v1/admin/makerspaces/1/shop/pos/sale/",
        "/api/v1/admin/makerspaces/1/shop/members/",
        "/api/v1/admin/makerspaces/1/shop/report/",
        "/api/v1/admin/makerspaces/1/shop/cash-sessions/",
        "/api/v1/admin/shop/cash-sessions/2/close/",
        "/api/v1/admin/shop/cash-sessions/2/confirm/",
        "/api/v1/member/shop/orders/",
        "/api/v1/member/shop/orders/2/",
        "/api/v1/member/shop/orders/2/cancel/",
        "/api/v1/public/m/demo/shop/",
        "/api/v1/public/m/demo/shop/products/",
        "/api/v1/public/m/demo/shop/products/filament/",
        "/api/v1/public/m/demo/shop/quote/",
        "/api/v1/public/m/demo/shop/email-code/",
        "/api/v1/public/m/demo/shop/orders/",
        "/api/v1/public/m/demo/shop/orders/order-token/",
        "/api/v1/public/m/demo/shop/orders/order-token/checkout/",
        "/api/v1/public/m/demo/shop/events/0e2b1c94-1f5a-4a0b-8f2a-2f1d3c4b5a60/offers/",
    ],
)
def test_no_shop_route_resolves(path):
    with pytest.raises(Resolver404):
        resolve(path)


def test_neighbouring_routes_still_resolve():
    assert resolve("/api/v1/admin/makerspaces/1/roles").url_name == "admin-role-list-create"
    assert resolve("/api/v1/member/makerspaces/1/referrals").url_name == "member-referrals"
    assert resolve("/api/v1/public/demo/machines").url_name == "public-machines"


def test_the_openapi_schema_does_not_advertise_shop():
    response = APIClient().get("/schema/?format=json")

    assert response.status_code == 200
    paths = yaml.safe_load(response.content)["paths"]
    assert [path for path in paths if "/shop/" in path] == []


def test_the_admin_registers_no_shop_models():
    assert {model._meta.label for model in admin.site._registry if model._meta.app_label == "shop"} == set()


def test_the_sidebar_offers_no_shop_entries():
    groups = UNFOLD["SIDEBAR"]["navigation"]
    titles = {str(item["title"]) for group in groups for item in group["items"]}

    assert {str(group["title"]) for group in groups}.isdisjoint({"Shop"})
    assert titles.isdisjoint({"Products", "Orders", "Order returns", "Stock movements", "Shop settings"})


def test_the_shop_sweep_is_not_scheduled():
    task = "apps.shop.tasks.sweep_shop_task"
    beat_tasks = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}
    runner_tasks = {dotted for _name, dotted, _minutes in SCHEDULED_TASKS}

    assert task not in beat_tasks
    assert task not in runner_tasks


def test_catalogue_rows_and_their_purge_collector_survive():
    space = make_space("retained-shop-product")
    image_key = f"shop/{space.pk}/filament.webp"
    product = ShopProduct.objects.create(makerspace=space, name="Filament", slug="filament", image_key=image_key)

    assert ShopProduct.objects.get(pk=product.pk).name == "Filament"
    assert {field.field_name for field in pii_fields_for("shop.ShopOrder")} == {"guest_name", "guest_email"}
    plan = purge_plan_for("shop")
    assert plan is not None
    assert plan.pii_labels == ("shop.ShopOrder",)
    assert plan.delete is purge.delete
    assert plan.public_image_keys(space) == [image_key]


def test_the_core_payment_ledger_keeps_a_shop_sale_readable():
    assert runtime_active("payments") is True
    assert resolve("/api/v1/admin/makerspace/1/payments").url_name == "payment-reconciliation-list"
    assert (
        resolve("/api/v1/admin/makerspace/1/payments/2/mark-offline").url_name
        == "payment-reconciliation-mark-offline"
    )

    space = make_space("retained-shop-sale")
    cashier = make_user("retained-shop-cashier")
    amount = Decimal("12.00")
    order = ShopOrder.objects.create(
        makerspace=space,
        channel=ShopOrder.Channel.POS,
        status=ShopOrder.Status.AWAITING_PAYMENT,
        currency="INR",
        pickup_code="SHOP42",
        subtotal=amount,
        total=amount,
        amount_due=amount,
        created_by=cashier,
    )
    payment = Payment.objects.create(
        makerspace=space,
        subject_type=Payment.SubjectType.SHOP_ORDER,
        subject_id=order.pk,
        subject_label=f"Shop order at {space.name}",
        amount=amount,
        currency="inr",
        provider=Payment.Provider.UNCLAIMED,
        created_by=cashier,
    )

    assert ShopOrder.objects.get(pk=order.pk).amount_due == amount
    retained = Payment.objects.get(pk=payment.pk)
    assert retained.subject_type == "shop_order"
    assert retained.subject_id == order.pk
    assert retained.subject_label == f"Shop order at {space.name}"
    assert retained.amount == amount
