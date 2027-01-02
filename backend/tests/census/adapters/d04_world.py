"""A small persisted world; domain-specific prerequisites stay caller-owned."""
from dataclasses import dataclass, field
from functools import cached_property
from uuid import uuid4


@dataclass
class World:
    space: object
    actor: object
    objects: dict
    now: object
    values: dict = field(default_factory=dict)

    @cached_property
    def clients(self):
        from tests.census.inventory_census_D07 import clients_for
        return clients_for(self.actor, self.space)


def seed_world(now):
    from apps.inventory.models import Category, InventoryProduct
    from tests.fixed_roles.helpers import staff_account
    from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

    name = "d04-" + uuid4().hex[:12]
    space = live_space(name, MODULE_KEYS)
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    actor = staff_account(space, name)
    category = Category.objects.create(makerspace=space, name="Census category")
    product = InventoryProduct.objects.create(makerspace=space, name="Census tool", category=category)
    return World(space, actor, {"category": category, "product": product,
                                "makerspace": space, "user": actor}, now)
