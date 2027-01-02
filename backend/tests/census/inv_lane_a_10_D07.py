"""D07 inventory lane A, part 10 (CEN-AE): builders for the consumable routes. Importing this module never touches the database.

`admin-consumable-use` / `admin-consumable-equipment-sources` look the product up among CONSUMABLE products of the space
(`InventoryProduct.is_consumable`); the census product is a plain tool, so the home control answers 403/404. The builder marks the
census product consumable (a quantity-tracked flag the product serializer writes) and the use request names a quantity and note.
"""
ROUTES = {"admin-consumable-use", "admin-consumable-equipment-sources"}


def consumable(operation, world):
    if operation.bare_name not in ROUTES:
        return {}
    from apps.inventory.models import InventoryProduct
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    product = local_row(InventoryProduct, world)
    with boundary_tenant_write(world.space.pk):
        InventoryProduct.objects.filter(pk=product.pk).update(is_consumable=True, tracking_mode="quantity")
    return {}


def facts(operation, world):
    if operation.bare_name == "admin-consumable-use":
        return {"quantity": 1, "note": "D07 lane A use"}
    return {}


BUILDERS = [consumable]
FACTS = [facts]
