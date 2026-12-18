"""The downtime ledger writer (machines D7, MT6), driven by machine status changes.

`status_tracking.change_status` calls `track` under the machine lock: going to
maintenance or offline opens a period (one open period per machine, DB-enforced), coming
back to idle or running closes it. Behind `machines.maintenance`; with it off nothing is
recorded, exactly release 1's behaviour.
"""

from django.utils import timezone
from django.db.models import Avg, Count, F, Q, Sum, Value
from django.db.models.functions import Coalesce, Greatest, Least
from apps.core.lock_order import lock_makerspaces
from apps.machines.constants import MACHINE_DOWNTIME_STATES
from apps.makerspaces.constants import MACHINES_MAINTENANCE


def _on(machine):
    from apps.makerspaces.platform import feature_enabled
    return feature_enabled(machine.makerspace, MACHINES_MAINTENANCE)


def track(machine, previous, status, *, actor=None, reason="", expected_back_at=None):
    from apps.audit.services import record

    from .models import MachineDowntime
    if previous == status or not _on(machine):
        return None
    open_row = MachineDowntime.objects.select_for_update().filter(machine=machine, ended_at__isnull=True).first()
    if open_row is not None and open_row.kind == "tagout":
        return open_row  # a safety tag-out is released only by `tagout.release`, never by a status change
    if open_row is not None and (status not in MACHINE_DOWNTIME_STATES or open_row.kind != status):
        open_row.ended_at, open_row.ended_by = timezone.now(), actor
        open_row.save(update_fields=["ended_at", "ended_by"])
        record(actor, "machine_downtime.ended", makerspace=machine.makerspace, target=machine,
               meta={"downtime_id": open_row.pk, "kind": open_row.kind})
        open_row = None
    if status in MACHINE_DOWNTIME_STATES and open_row is None:
        row = MachineDowntime.objects.create(
            makerspace_id=machine.makerspace_id, machine=machine, kind=status, reason=str(reason or "")[:300],
            expected_back_at=expected_back_at, started_by=actor)
        record(actor, "machine_downtime.started", makerspace=machine.makerspace, target=machine,
               meta={"downtime_id": row.pk, "kind": status})
        return row
    return open_row


def update_open(machine, actor, *, reason=None, expected_back_at=None):
    """Staff learn more while a machine is down: reason and expected-back stay editable."""
    from apps.audit.services import record

    from .models import MachineDowntime
    lock_makerspaces((machine.makerspace_id,), role="write")
    row = MachineDowntime.objects.select_for_update().filter(machine=machine, ended_at__isnull=True).first()
    if row is None:
        return None
    if reason is not None:
        row.reason = str(reason)[:300]
    if expected_back_at is not None:
        row.expected_back_at = expected_back_at
    row.save(update_fields=["reason", "expected_back_at"])
    record(actor, "machine_downtime.updated", makerspace=machine.makerspace, target=machine,
           meta={"downtime_id": row.pk})
    return row


def summary(machine, *, days=30, now=None):
    """Uptime over the window and mean duration of repairs closed by its end."""
    from datetime import timedelta

    from .models import MachineDowntime
    if days <= 0:
        raise ValueError("days must be positive")
    now = now or timezone.now()
    since = now - timedelta(days=days)
    rows = MachineDowntime.objects.filter(
        machine=machine, makerspace_id=machine.makerspace_id, started_at__lt=now,
    ).filter(Q(ended_at__isnull=True) | Q(ended_at__gt=since))
    totals = rows.aggregate(
        periods=Count("pk"),
        down=Sum(Least(Coalesce("ended_at", Value(now)), Value(now)) - Greatest("started_at", Value(since))),
        repair=Avg(F("ended_at") - F("started_at"), filter=Q(ended_at__lte=now)),
    )
    down = (totals["down"] or timedelta()).total_seconds()
    repair = totals["repair"]
    window = (now - since).total_seconds()
    return {"days": days, "uptime_percent": round(100 * max(window - down, 0) / window, 1),
            "periods": totals["periods"],
            "mean_hours_to_repair": round(repair.total_seconds() / 3600, 1) if repair is not None else None}
