"""COMP-1 (decision 976): three more "Waiting on me" counters, merged into their areas by `build_attention`.

* `presence_here_now` (area people) -- people checked in right now, counted through the same reach as the staff presence
  roster: `manage_members`, `rbac.scope_by_action`, and the member-unit narrowing of decision 963 (a unit-scoped actor
  never counts a person outside their units). Module `presence` must be live.
* `to_buy_waiting` (area lending) -- To-Buy lines still `requested`, through `procurement.access.scope_items` (stream and
  machine-type reach; a stream whose parent switch is off is not counted).
* `supervised_today` (area machines) -- supervised sessions opened today (the space's local day) that the actor leads or
  whose machine they manage, the same rule as the supervised session list. Needs `machines.supervised_sessions`.

Counts only; each builder is called inside `build_attention`'s per-area guard, so a failure reports the area in `errors`.
"""

from datetime import timedelta

from apps.accounts import rbac
from apps.makerspaces.local_time import local_day_bounds, to_local
from apps.makerspaces.platform import module_enabled

A = rbac.Action


def _item(key, count, tab, **filters):
    from apps.operations.dashboard_attention import item
    return item(key, count, tab, **filters)


def presence_items(actor, space, now):
    from apps.presence import policy
    from apps.presence.display import present_rows
    if not (module_enabled(space, "presence") and rbac.can(actor, A.MANAGE_MEMBERS, space.pk)):
        return []
    try:
        policy.require_enabled(space)
    except Exception:  # NotFound: tombstoned, unservable or switched off
        return []
    from apps.makerspaces.member_unit_scope import narrow_user_queryset
    rows = rbac.scope_by_action(actor, A.MANAGE_MEMBERS, present_rows(space))
    rows = narrow_user_queryset(rows, actor, space.pk, "account_id", A.MANAGE_MEMBERS)
    return [_item("presence_here_now", rows.count(), "members", section="presence")]


def to_buy_items(actor, space, now):
    from apps.procurement import access
    from apps.procurement.models import ToBuyItem
    if not (access.can_use(actor, space.pk) and access.switched_kinds(space.pk)):
        return []  # no stream, or every parent To-Buy switch is off
    rows = access.scope_items(ToBuyItem.objects.all(), actor, space.pk).filter(status=ToBuyItem.Status.REQUESTED)
    return [_item("to_buy_waiting", rows.count(), "tobuy", status="requested")]


def supervised_items(actor, space, now):
    from apps.machines import access, supervised
    from apps.machines.models import SupervisedSession
    if not (module_enabled(space, "machines") and supervised.supervised_on(space)):
        return []
    today = to_local(space, now).date()
    start = local_day_bounds(space, today)[0]
    end = local_day_bounds(space, today + timedelta(days=1))[0]
    rows = SupervisedSession.objects.filter(makerspace=space, opened_at__gte=start, opened_at__lt=end
                                            ).select_related("machine", "machine__machine_type")
    count = sum(1 for row in rows if row.instructor_id == actor.pk or access.can_manage_machine(actor, row.machine))
    if not count and not rbac.can(actor, A.MANAGE_MACHINES, space.pk):
        return []  # a plain member who leads nothing has no such tile
    return [_item("supervised_today", count, "machines", work_queue="supervised_today")]


EXTRAS = {"people": presence_items, "lending": to_buy_items, "machines": supervised_items}
