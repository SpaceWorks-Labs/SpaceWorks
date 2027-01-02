"""Join every uncovered live D02 mount to the existing shared request factory."""
from functools import lru_cache

from tests.census.adapters.d02_replay import world_for
from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.input_inventory_census_D09 import operations
from tests.census.registry_census_D02 import EXEMPTIONS, PROOFS
from tests.census.routes_census_D02 import mounted


def contract_key(operation):
    return operation.view_key + ":" + operation.method


@lru_cache(maxsize=1)
def uncovered_operations():
    live = {("/" + row.template.lstrip("^/"), row.name, row.key) for row in mounted()
            if row.key not in PROOFS and row.key not in EXEMPTIONS}
    result = tuple(op for op in operations() if (
        op.path, op.name, contract_key(op)) in live)
    scheduled = {(op.path, op.name, contract_key(op)) for op in result}
    assert scheduled == live, {"unwired_D02_mounts": sorted(live - scheduled)}
    return result


def seeded_world(*, active_event=False, admission_owner=False):
    # Reuse existing domain builders, not a second model/serializer factory.
    from tests.census.adapters.d10_factory import seeded_world as seed
    from tests.events.checkin_helpers import register
    from apps.makerspaces.models import MakerspaceMembership
    from django.utils import timezone

    base = seed()
    # The account is a real single-person fixture, including contacts required
    # by the ordinary registration and booking writers (not an anonymous shell).
    base.actor.email, base.actor.phone = "d02-manager@example.test", "+919876543210"
    base.actor.display_name = "D02 Maker"
    base.actor.save(update_fields=["email", "phone", "display_name"])
    base.actor.email_verified_at = timezone.now()  # a new address clears its stamp, so the stamp is saved after it
    base.actor.save(update_fields=["email_verified_at"])
    if active_event:
        from datetime import timedelta
        event = base.objects["event"]
        # Establish the initial clock window before creating any participation,
        # answers, stages or date-dependent policy snapshots.
        event.starts_at, event.ends_at = timezone.now() - timedelta(hours=1), timezone.now() + timedelta(hours=3)
        event.save(update_fields=["starts_at", "ends_at"])
    # One person can hold both tracks. A second User made local_row(User)
    # ambiguous for every owner/leader/created_by FK in the shared factory.
    role = base.space.roles.get(slug="member")
    MakerspaceMembership.objects.get_or_create(
        makerspace=base.space, user=base.actor,
        defaults={"role": role.legacy_role or "custom", "assigned_role": role, "status": "active"})
    from tests.census.adapters.d02_construction_keys import construction_keys
    with construction_keys(base.space):
        registration = None if admission_owner else register(base.objects["event"], base.actor)
        if registration is not None:
            base.objects["registration"] = registration
        base.objects["member"] = base.actor
        from tests.census.adapters.d02_programme_world import seed_programme
        seed_programme(base.objects, base.objects["event"], base.actor, registration,
                       participant=not admission_owner, workflow=True)
    return world_for(base.space, base.actor, **base.objects)


def bindings_for(operation, world):
    from tests.census.adapters.d02_bindings import bindings_for as bind
    return bind(operation, world, _owner_model(operation))


def prepare(operation, world, transport):
    """Every uncovered mount calls here before selecting a semantic oracle."""
    from tests.census.adapters.d02_preparation import prepare as shared
    from tests.census.adapters.d02_workflow_worlds import for_operation
    from tests.census.adapters.d02_construction_keys import construction_keys
    with construction_keys(world.space):
        for_operation(operation, world)
        return shared(operation, world, transport, bindings_for(operation, world))


def _owner_model(operation):
    from apps.accounts.programme_route_catalog import BY_NAME
    from apps.makerspaces.origin_scope_routes import MODEL_LOOKUPS

    name = operation.name.rsplit(":", 1)[-1]
    if name in MODEL_LOOKUPS:
        return MODEL_LOOKUPS[name][0]
    # The programme catalogue also includes member routes, which deliberately
    # are not part of the staff origin-scope lookup table.
    kind = BY_NAME.get(name, ((), None))[1]
    return {"event": "events.Event", "series": "events.EventSeries"}.get(kind)


@lru_cache(maxsize=1)
def factory_contracts():
    """Code-derived oracles are separate from successful HTTP execution."""
    from tests.census.adapters.d02_contracts import receipt_contract

    contracts, gaps = {}, {}
    for operation in uncovered_operations():
        key = contract_key(operation)
        if key in contracts or key in gaps:
            continue
        try:
            contracts[key] = receipt_contract(operation.view_key, operation.method)
        except UnsupportedAdapter as error:
            gaps[key] = str(error)
    return contracts, gaps
