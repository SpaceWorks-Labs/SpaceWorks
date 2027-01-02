"""Clock stamps on real card, device-display and maintenance writes."""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from django.db import transaction

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def publish(invoke, case, patch):
    from apps.card_designs import designs
    from apps.card_designs.models import CardDesign, CardDesignApproval
    from apps.events.models import Event

    world, end = seed_world(case.now), case.bounds[1]
    # Document validation has its own census and design tests. Keep the real
    # approval and publication path to check withdrawal and reconcile clocks.
    patch.setattr(designs, "validated", lambda maker_id, document, *, domain=None, **_more: document)
    for at in (end - EDGE, end, end + EDGE):
        event = Event.objects.create(makerspace=world.space, title="Proof", starts_at=end, ends_at=end + timedelta(hours=1))
        row = CardDesign.objects.create(makerspace=world.space, event=event, domain="event_card", document={})
        pending = CardDesignApproval.objects.create(design=row, revision=row.revision, requested_by=world.actor)
        freeze(patch, at)
        assert invoke(world.actor, row).pk == row.pk
        row.refresh_from_db()
        pending.refresh_from_db()
        assert (pending.decision, pending.decided_at, pending.decided_by_id) == ("withdrawn", at, world.actor.pk)
        assert (row.status, row.published_at, row.event_reconcile_due_at) == ("published", at, at)


def provision_display(invoke, case, patch):
    from apps.presence.display_pairing import digest

    world, end = seed_world(case.now), case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at)
        submission = NS(key=str(uuid4()), payload="proof")
        row, token = invoke(world.actor, world.space, {"name": "Lobby display"}, submission=submission)
        freeze(patch, at + timedelta(minutes=1))
        same, replayed = invoke(world.actor, world.space, {"name": "Lobby display"}, submission=submission)
        assert (same.pk, replayed, same.claimed_at, same.code_expires_at) == (row.pk, token, at, at)
        assert same.token_digest == digest(token)


def volunteer_reconcile(invoke, case, patch):
    from apps.makerspaces.models_volunteer import VolunteerHourEntry

    world, end = seed_world(case.now), case.bounds[1]
    for index, at in enumerate((end - EDGE, end, end + EDGE), 1):
        row = VolunteerHourEntry.objects.create(makerspace=world.space, member=world.actor, source="event_shift",
                                                source_ref=index, minutes=30, worked_on=case.date)
        freeze(patch, at)
        with transaction.atomic():
            invoke(world.actor, NS(makerspace_id=world.space.pk, pk=index, minutes=0))
        row.refresh_from_db()
        assert (row.status, row.reviewed_at, row.reviewed_by_id, row.minutes) == ("rejected", at, world.actor.pk, 30)


def move_asset(invoke, case, patch):
    from apps.inventory.models import InventoryAsset
    from apps.maintenance.repairs.models_service import SubjectMaintenanceSchedule

    world, end = seed_world(case.now), case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        asset = InventoryAsset.objects.create(makerspace=world.space, product=world.objects["product"], asset_tag=uuid4().hex)
        schedule = SubjectMaintenanceSchedule.objects.create(makerspace=world.space, asset=asset, subject_type="inventory_asset",
                                                              interval_days=7, next_due=case.date)
        freeze(patch, at)
        with transaction.atomic():
            assert invoke(asset) == [schedule.pk]
        freeze(patch, at + EDGE)
        with transaction.atomic():
            assert invoke(asset) == []
        schedule.refresh_from_db()
        assert (schedule.is_active, schedule.updated_at, schedule.next_due) == (False, at, case.date)


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("card_designs.designs", "publish", publish),
        ("presence.display_provision", "provision", provision_display),
        ("events.volunteer_hours_adapter", "reconcile_imported_hours", volunteer_reconcile),
        ("maintenance.asset_moves", "prepare_asset_move", move_asset),
    )
}
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/card_designs/designs.py::publish",  # a callee of publish
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
