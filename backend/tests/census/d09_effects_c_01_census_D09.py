"""D09 lane C shard 01: member-notify watch on an out-of-stock public item (decision 922)."""
from tests.census.generated_service_effects_census_D09 import Effect, register
from tests.census.generated_service_setup_census_D09 import enable_features


def watch_ready(world):
    """An out-of-stock, public, non-archived product with status-only availability; the notify-me switch is on."""
    from apps.inventory.models import InventoryProduct

    enable_features(world, "inventory.notify_when_back")
    product = InventoryProduct.objects.create(
        makerspace=world.space, name="Census watch item", is_public=True, public_availability_mode="status_only",
        total_quantity=1, available_quantity=0)
    return {"pk": product.pk}


register("apps.inventory.views_watch.PublicInventoryWatchView", "POST", Effect(
    graph_bound=640,
    audit=("inventory.watch_subscribed",), tables=("inventory.InventoryWatch",), rows={"inventory.InventoryWatch": {}},
    scope={"inventory.InventoryWatch": {"user": "actor", "makerspace": "space"}},
    sources=("apps.inventory.notify_me.subscribe",),
    gates=("public_inventory", "inventory.notify_when_back"),
    setup=watch_ready,
    outsider={"browser": (403, "membership_required"), "native": (403, "permission_denied")},
))
