"""R1: typed stocktake conflicts remain handled on the non-DRF control surface."""
import pytest
from django.contrib import admin, messages
from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.inventory.models import InventoryProduct
from apps.operations import services
from apps.operations.admin import StocktakeSessionAdmin
from apps.operations.models import InventoryAdjustment, StocktakeLine, StocktakeSession
from tests.return_helpers import make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_stocktake]


def world():
    space = make_space("stocktake-admin-r1")
    actor = User.objects.create_superuser(username="stocktake-admin-r1")
    stocktake = services.create_stocktake(actor, space, {})
    product = InventoryProduct.objects.create(
        makerspace=space, name="R1 tools", total_quantity=10, available_quantity=10)
    return actor, stocktake, product, StocktakeSessionAdmin(StocktakeSession, admin.site)


def request_for(actor, path, data):
    request = RequestFactory().post(path, data)
    request.user, request.session = actor, {}
    request._messages = FallbackStorage(request)
    return request


def effects(stocktake, product):
    return (
        tuple(StocktakeSession.objects.filter(pk=stocktake.pk).values()),
        tuple(InventoryProduct.objects.filter(pk=product.pk).values()),
        StocktakeLine.objects.count(), InventoryAdjustment.objects.count(),
        AuditLog.objects.count(),
    )


@pytest.mark.parametrize("action,detail", [
    ("complete_selected", "Only counting stocktakes can be completed."),
    ("approve_selected", "Only completed stocktakes can be approved."),
    ("apply_adjustments_selected", "Only approved stocktakes can be applied."),
])
def test_invalid_admin_bulk_action_redirects_with_one_error_and_no_mutation(action, detail):
    actor, stocktake, product, model_admin = world()
    StocktakeSession.objects.filter(pk=stocktake.pk).update(status="cancelled")
    request = request_for(actor, reverse("admin:operations_stocktakesession_changelist"), {
        "action": action, ACTION_CHECKBOX_NAME: [str(stocktake.pk)], "control_confirmed": "yes",
    })
    before = effects(stocktake, product)
    response = model_admin.response_action(request, StocktakeSession.objects.filter(pk=stocktake.pk))
    assert response.status_code == 302
    assert response.url == request.path
    assert [(item.level, str(item)) for item in request._messages] == [
        (messages.ERROR, f"{stocktake.pk}: {detail}")]
    assert effects(stocktake, product) == before


@pytest.mark.allow_unadmitted_write(reason="The test itself completes the count inside the request.")
def test_admin_count_race_returns_form_error_without_a_count_or_audit(monkeypatch):
    actor, stocktake, product, model_admin = world()
    request = request_for(actor, reverse("admin:operations_stocktakesession_count", args=[stocktake.pk]), {
        "product": product.pk, "counted_quantity": 10, "condition": "available", "notes": "raced count",
    })
    add_line = services.add_stocktake_line
    refused_state = []

    def completion_wins(actor, stale_stocktake, payload):
        # The admin read/validated COUNTING; another transaction completed it
        # before the service acquires its lock. Keep the real locked guard.
        assert stale_stocktake.status == "counting"
        StocktakeSession.objects.filter(pk=stocktake.pk).update(status="completed")
        refused_state.append(effects(stocktake, product))
        return add_line(actor, stale_stocktake, payload)

    monkeypatch.setattr(services, "add_stocktake_line", completion_wins)
    response = model_admin.count_line_view(request, str(stocktake.pk))
    assert response.status_code == 200
    assert response.context_data["form"].non_field_errors() == [
        "Cannot add count lines after stocktake is completed."]
    assert len(refused_state) == 1
    assert effects(stocktake, product) == refused_state[0]
    assert list(request._messages) == []
