"""D07-INV lane D shard (machines, backup, tenant_migration, presence, analytics, managed_hosting, events:admin).

Loaded by `inv_lanes_D07` (import touches no database). Builders return PATH bindings made by the writers production
uses and are cached in `world.objects`; an operation outside the families below gets `{}`.
"""


def _is(operation, *names):
    return operation.bare_name in names


def machine_type_children(operation, world):
    """`type_id` is a MachineType of the home space (the sampler finds no model for it); the consumable `pk` is the space's local
    row made valid for the update validators (see below)."""
    from apps.machines.models import MachineType, MachineTypeConsumable
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    if not _is(operation, "machine-type-consumables", "machine-type-consumable-detail"):
        return {}
    kind = local_row(MachineType, world)
    found = {"type_id": kind.pk}
    if _is(operation, "machine-type-consumable-detail"):
        # the slot probe has already taken `local_row(MachineTypeConsumable)` as THE local row, so the bound pk must be that
        # row; the generic constructor writes an empty `record_by` and a key the update validators refuse, so make it valid.
        row = local_row(MachineTypeConsumable, world)
        with boundary_tenant_write(world.space.pk):
            MachineTypeConsumable.objects.filter(pk=row.pk).update(key="d07_lane_d", name="D07 lane D", unit="g",
                                                                   record_by=["staff"])
        found["pk"] = row.pk
    return found


def material_witness(operation, world):
    """The materials list answers one row of the home space (the declared non-empty page witness); the generic constructor
    writes colours the model validator refuses."""
    if not _is(operation, "machine-materials") or operation.method != "GET":
        return {}
    from apps.machines.models import MachineMaterial, MachineType
    from apps.tenant_migration.gate_runtime import boundary_tenant_write
    from tests.census.adapters.d07_models import local_row
    kind = local_row(MachineType, world)
    if not MachineMaterial.objects.filter(makerspace=world.space, machine_type=kind).exists():
        with boundary_tenant_write(world.space.pk):
            world.objects["d07_lane_d_material"] = MachineMaterial.objects.create(
                makerspace=world.space, machine_type=kind, name="D07 lane D PLA", colours=["Red"])
    return {}


def display_players(operation, world):
    """`<pk>/players` addresses a DisplayScreen of the space; its body names real AnthiasPlayers of the same space."""
    if not _is(operation, "admin-presence-display-players"):
        return {}
    from apps.presence.models_display import DisplayScreen
    from tests.census.adapters.d07_models import local_row
    return {"pk": local_row(DisplayScreen, world).pk}


def display_players_fact(operation, world):
    if not _is(operation, "admin-presence-display-players"):
        return {}
    from apps.presence.models_anthias import AnthiasPlayer
    from tests.census.adapters.d07_models import local_row
    return {"player_ids": [local_row(AnthiasPlayer, world).pk]}


BUILDERS = (machine_type_children, material_witness, display_players)
FACTS = (display_players_fact,)


# ---- exports credited by the guards (each is backed by an executed case of test_inv_lane_d_01_D07.py) ----
_CASE = "tests/census/test_inv_lane_d_01_D07.py::test_machine_request_id_conceals_foreign_and_missing_value["
_PROFILES = "apps.machines.serializers_consumable_profiles."

# Obligation 3: the materials list reads `?machine_type_id=`; foreign and missing both answer the same canonical 404 (passing case).
SOURCE_INPUT_HTTP_CASES = {("apps/machines/views_materials.py", 168, "machine_type_id"): _CASE + "machine-materials@@GET@@machine_type_id]"}

# Obligation 4: the machine request relations. Seven of the eight probes are strict xfails of a PRODUCT DEFECT (see the report).
RUNTIME_RELATIONS = {
    (_PROFILES + "ConsumableDefinitionSerializer", "consumable_pool"), (_PROFILES + "ConsumableDefinitionSerializer", "product"),
    (_PROFILES + "ConsumableDefinitionUpdateSerializer", "consumable_pool"), (_PROFILES + "ConsumableDefinitionUpdateSerializer", "product"),
    ("apps.machines.serializers_consumables.LinkMachineConsumableSerializer", "product_id"),
    ("apps.machines.serializers_machines.MachineSerializer", "machine_type_id"),
    ("apps.machines.views_materials.MaterialSerializer", "machine_type"),
}


def _related():
    """The explicit `*RelatedField(...)` lines behind those relations (obligation 2), computed from the source, not typed."""
    from apps.machines.serializers_consumable_profiles import ConsumableDefinitionSerializer, ConsumableDefinitionUpdateSerializer
    from apps.machines.serializers_consumables import LinkMachineConsumableSerializer
    from apps.machines.serializers_machines import MachineSerializer
    from tests.census.inv_relations_D07 import declarations_of
    found = set()
    for serializer, field in ((ConsumableDefinitionSerializer, "consumable_pool"), (ConsumableDefinitionSerializer, "product"),
                              (ConsumableDefinitionUpdateSerializer, "product"), (LinkMachineConsumableSerializer, "product_id"),
                              (MachineSerializer, "machine_type_id")):
        found |= declarations_of(serializer, field)
    return found


def __getattr__(name):
    """RELATED_DECLARATIONS needs the app registry; build it on first use, not at shard import."""
    if name == "RELATED_DECLARATIONS":
        return _related()
    raise AttributeError(name)


# Reviewed answers of the native `pk` slot probe that differ from the generic oracle (decision 1081, item 2). `foreign_answer`
# gives a NATIVE foreign object the uniform 403 because it assumes the origin-scope registry resolves `pk`; these views are not
# in `MODEL_LOOKUPS`: they look the child up inside the already-authorized home makerspace, so a foreign and a missing id both
# answer the canonical 404 `not_found`, exactly like the browser transport (which passes the same cases). value = (answer,
# source file:line of the lookup). The shared probe needs a hook that reads this export; the browser half of each case passes now.
SLOT_ORACLE_OVERRIDES = {
    (("admin-anthias-player", "DELETE", "/api/v1/admin/makerspace/<int:makerspace_id>/anthias-players/<int:pk>"), "pk", "native"): ("404 not_found", "apps/presence/views_anthias.py:67-70"),
    (("admin-anthias-player", "PATCH", "/api/v1/admin/makerspace/<int:makerspace_id>/anthias-players/<int:pk>"), "pk", "native"): ("404 not_found", "apps/presence/views_anthias.py:67-70"),
    (("admin-anthias-player-sync", "POST", "/api/v1/admin/makerspace/<int:makerspace_id>/anthias-players/<int:pk>/sync"), "pk", "native"): ("404 not_found", "apps/presence/views_anthias.py:67-70"),
    (("admin-anthias-player-test", "POST", "/api/v1/admin/makerspace/<int:makerspace_id>/anthias-players/<int:pk>/test"), "pk", "native"): ("404 not_found", "apps/presence/views_anthias.py:67-70"),
    (("admin-event-category-detail", "DELETE", "/api/v1/admin/makerspaces/<int:makerspace_id>/event-categories/<int:pk>/"), "pk", "native"): ("404 not_found", "apps/events/views_ticketing_edit.py:29-32"),
    (("admin-event-category-detail", "PATCH", "/api/v1/admin/makerspaces/<int:makerspace_id>/event-categories/<int:pk>/"), "pk", "native"): ("404 not_found", "apps/events/views_ticketing_edit.py:29-32"),
    (("admin-presence-display-detail", "DELETE", "/api/v1/admin/makerspace/<int:makerspace_id>/presence-displays/<int:pk>"), "pk", "native"): ("404 not_found", "apps/presence/display_pairing.py:189-193"),
    (("admin-presence-display-detail", "PATCH", "/api/v1/admin/makerspace/<int:makerspace_id>/presence-displays/<int:pk>"), "pk", "native"): ("404 not_found", "apps/presence/display_pairing.py:189-193"),
    (("admin-presence-display-players", "PUT", "/api/v1/admin/makerspace/<int:makerspace_id>/presence-displays/<int:pk>/players"), "pk", "native"): ("404 not_found", "apps/presence/display_pairing.py:189-193"),
    (("admin-presence-display-rotate", "POST", "/api/v1/admin/makerspace/<int:makerspace_id>/presence-displays/<int:pk>/link"), "pk", "native"): ("404 not_found", "apps/presence/display_pairing.py:189-193"),
    (("machine-type-consumable-detail", "DELETE", "/api/v1/admin/makerspaces/<int:makerspace_id>/machine-types/<int:type_id>/consumables/<int:pk>"), "pk", "native"): ("404 not_found", "apps/machines/views_consumable_profiles.py:66-70"),
    (("machine-type-consumable-detail", "PATCH", "/api/v1/admin/makerspaces/<int:makerspace_id>/machine-types/<int:type_id>/consumables/<int:pk>"), "pk", "native"): ("404 not_found", "apps/machines/views_consumable_profiles.py:66-70"),
}
