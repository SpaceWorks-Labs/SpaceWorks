"""COMP-1 (decision 976): two more Schedule layers, `downtime` and `followups`.

`schedule.py` and `schedule_loans.py` are pinned by the D04 census, so like the loans layer this one wraps the existing
builder instead of editing it: the route calls `build_schedule_full`, which merges these entries into the payload and
re-sorts, re-caps and re-groups it as one.

* `downtime` -- machine out-of-service periods (maintenance, offline, tag-out) that overlap the window, from the downtime
  ledger. Needs the `machines` module and MANAGE_MACHINES, and only machines in the actor's machine scope appear.
* `followups` -- incident follow-up actions that are not done and fall due inside the window. Needs `safety.incidents`
  and the right to record incidents; only incidents the actor's reader reach covers (`visible_incidents`) appear.
"""

from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.makerspaces.platform import module_enabled
from apps.operations.schedule import MAX_ENTRIES, entry, parse_window
from apps.operations.schedule_loans import ALL_LAYERS as BASE_LAYERS, build_schedule_with_loans
from apps.makerspaces.local_time import local_day_bounds, to_local

DOWNTIME, FOLLOWUPS = "downtime", "followups"
EXTRA_LAYERS = (DOWNTIME, FOLLOWUPS)
ALL_LAYERS = (*BASE_LAYERS, *EXTRA_LAYERS)


def downtime_available(actor, space):
    return module_enabled(space, "machines") and rbac.can(actor, rbac.Action.MANAGE_MACHINES, space.pk)


def followups_available(actor, space):
    from apps.maintenance.incidents import scope
    return scope.incidents_on(space) and scope.can_record(actor, space)


def downtime_rows(actor, space, low, high):
    from django.db.models import Q
    from apps.machines.access_scoping import scope_machines_for_actor
    from apps.machines.models import Machine, MachineDowntime
    fleet = scope_machines_for_actor(actor, Machine.objects.filter(makerspace=space)).values("pk")
    rows = MachineDowntime.objects.filter(makerspace=space, machine__in=fleet, started_at__lt=high).filter(
        # A downtime with no length, exactly at `low`, ends there too and still belongs to this window.
        Q(ended_at__isnull=True) | Q(ended_at__gt=low) | Q(started_at__gte=low)).select_related("machine").order_by("started_at")
    out = []
    for row in rows[:MAX_ENTRIES]:
        end = max(row.ended_at or row.expected_back_at or high, row.started_at)
        out.append(entry(DOWNTIME, "machines", row.pk, gettext("Down: {name}").format(name=row.machine.name), row.started_at, end,
                         "ended" if row.ended_at else row.kind, "machines", machine=row.machine_id))
    return out


def followup_rows(actor, space, low, high, now):
    from apps.maintenance.incidents import scope
    from apps.maintenance.incidents.models import IncidentAction
    first, last = to_local(space, low).date(), to_local(space, high).date()
    today = to_local(space, now).date()
    incidents = scope.visible_incidents(actor, space).values("pk")
    rows = IncidentAction.objects.filter(incident__in=incidents, done_at__isnull=True, due_date__gte=first,
                                         due_date__lt=last).order_by("due_date", "pk")
    out = []
    for row in rows[:MAX_ENTRIES]:
        at = local_day_bounds(space, row.due_date)[0]
        status = "overdue" if row.due_date < today else "due"
        out.append(entry(FOLLOWUPS, "safety", row.pk, row.description, at, at, status,
                         "incidents", id=row.incident_id))
    return out


def build_schedule_full(actor, space, *, start=None, end=None, layers=None, now=None):
    """`build_schedule_with_loans` plus the `downtime` and `followups` layers, as one payload."""
    now = now or timezone.now()
    base = [layer for layer in (layers or []) if layer not in EXTRA_LAYERS]
    # A filter naming only extra layers must still hand the builder a non-empty list, or it returns every layer.
    payload = build_schedule_with_loans(actor, space, start=start, end=end, now=now,
                                        layers=(base or ["none"]) if layers else None)
    available = [layer for layer, ok in ((DOWNTIME, downtime_available), (FOLLOWUPS, followups_available))
                 if ok(actor, space)]
    payload["layers"] = [*payload["layers"], *available]
    wanted = [layer for layer in available if not layers or layer in layers]
    if not wanted:
        return payload
    _first, _last, low, high = parse_window(space, start, end, now)
    extra = []
    if DOWNTIME in wanted:
        extra += downtime_rows(actor, space, low, high)
    if FOLLOWUPS in wanted:
        extra += followup_rows(actor, space, low, high, now)
    rows = sorted(payload["entries"] + extra, key=lambda row: (row["starts_at"], row["layer"], row["id"]))[:MAX_ENTRIES]
    groups = {}
    for row in rows:
        groups[row["area"]] = groups.get(row["area"], 0) + 1
    payload["entries"] = rows
    payload["groups"] = [{"area": area, "count": count} for area, count in sorted(groups.items())]
    return payload


__all__ = ["ALL_LAYERS", "EXTRA_LAYERS", "build_schedule_full"]
