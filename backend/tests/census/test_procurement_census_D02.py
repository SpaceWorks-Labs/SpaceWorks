"""A retried To-Buy submission retains one audited draft."""
import pytest
from django.urls import reverse
from django.utils.crypto import salted_hmac

from apps.audit.models import AuditLog
from apps.procurement.models import ToBuyItem
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.inventory_census_D07 import answer
from tests.fixed_roles.helpers import staff_account
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory]
CASES = ("apps.procurement.views_items.ToBuyListCreateView:POST",)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_procurement_replay_preserves_one_draft_and_refuses_changed_quantity(transport):
    space = live_space("d02-purchase-draft", MODULE_KEYS, features={"loans.enabled", "inventory.tobuy"})
    actor = staff_account(space, "d02-purchase-manager", "inventory_manager")
    world = world_for(space, actor)
    path = reverse("procurement:to-buy-list", args=[space.pk])
    request = prepare_replay(world, path, transport=transport, values={"name": "Spare clamp", "quantity": 2})
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    different = request.changed({"quantity": 3})
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    rows = ToBuyItem.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="procurement.item_added")
    assert rows.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    row, receipt = rows.get(), audits.get()
    assert (row.name, row.quantity, row.kind, row.status, row.created_by_id) == (
        "Spare clamp", 2, "hardware", "requested", actor.pk,
    )
    assert (first.data["id"], first.data["quantity"], first.data["status"], first.data["purchase_recorded"]) == (
        row.pk, 2, "requested", False,
    )
    assert receipt.target_id == str(row.pk)
    assert receipt.meta["retry_key"] == salted_hmac("procurement-create-key", key, algorithm="sha256").hexdigest()
    assert receipt.meta["retry_digest"]

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    assert "Idempotency-Replayed" not in first.headers and replay.headers["Idempotency-Replayed"]
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_conflict"), conflict.data
    assert rows.get().pk == row.pk and audits.get().pk == receipt.pk
    unchanged(before)
