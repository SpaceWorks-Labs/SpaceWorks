"""Round 14 shard 04 (decisions 760, 898): the events heavy world - a published event in a space with the events module and the broadcast capability on.

A scheduled event broadcast is released once ``available_at <= now`` (inclusive). Released means it left ``scheduled`` - either ``queued`` (the audience check passed) or ``cancelled`` (the
sender lost authority); both are a decision taken AT the boundary, so the oracle is the row's own status. The worker queue is never reached (the enqueue is an ``on_commit`` hook).

* ``programme.broadcast_schedule.release_due``  one campaign, the real locked workflow
* ``programme.broadcast_schedule.resume_scheduled_broadcasts``  the recovery sweep that finds due campaigns (and its Beat entry, credited through it)
"""
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r14_world_census_D04 import at
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key


def _scheduled(tenant, value):
    from apps.events.models import Event
    from apps.events.models_broadcasts import EventBroadcast, EventBroadcastPreview
    space = tenant.space
    space.enabled_modules = sorted(set(space.enabled_modules) | {"events"})
    space.enabled_features = sorted(set(space.enabled_features) | {"events.broadcasts"})
    space.save(update_fields=["enabled_modules", "enabled_features"])
    with at(value):
        event = fill(Event, tenant.ctx, makerspace=space)
        row = fill(EventBroadcast, tenant.ctx, makerspace=space, event=event, created_by=tenant.actor, status="draft", render_schema_version=2)
        # The scheduled-proof constraint wants a schema-2 campaign with a confirmed preview, which can only exist once the campaign row does.
        preview = fill(EventBroadcastPreview, tenant.ctx, campaign=row, created_by=tenant.actor, content_sha256="0" * 64, revision="r", recipient_count=0)
        EventBroadcast.objects.filter(pk=row.pk).update(status="scheduled", available_at=value, confirmed_preview=preview)
        return EventBroadcast.objects.get(pk=row.pk)


def _released(by_row):
    def call(invoke, tenant, instant, row):
        from apps.events.models_broadcasts import EventBroadcast
        invoke(row.pk) if by_row else invoke()
        return {row.pk} if EventBroadcast.objects.get(pk=row.pk).status != "scheduled" else set()
    return call


_B = "events.programme.broadcast_schedule"
CASES = {
    key(_B, name): liveness(key(_B, name), ((_scheduled, "due_lte", ZERO),), _released(by_row), scoped=False, per_probe=True)
    for name, by_row in (("release_due", True), ("resume_scheduled_broadcasts", False))
}
DATABASE_CASES = set(CASES)
