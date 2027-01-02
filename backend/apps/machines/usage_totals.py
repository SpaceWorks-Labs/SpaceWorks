"""Combine service runs and independent usage without joining two ledgers."""

from decimal import Decimal

from django.db.models import DecimalField, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Cast, Coalesce, Round

from apps.machines.models import Machine, MachineServiceRequest, MachineUsageEntry

Status = MachineServiceRequest.Status
COMPLETED = (Status.COMPLETED, Status.COLLECTED, Status.UNCOLLECTED)
RUN_STATUS = (*COMPLETED, Status.FAILED, Status.CANCELLED)


def _during(field, start, end):
    bounds = {}
    if start is not None:
        bounds[f"{field}__gte"] = start
    if end is not None:
        bounds[f"{field}__lt"] = end
    return Q(**bounds)


def annotate_machine_usage(queryset, *, start=None, end=None):
    runs = MachineServiceRequest.objects.filter(
        makerspace_id=OuterRef("makerspace_id"), assigned_machine_id=OuterRef("pk"),
        actual_minutes__gt=0,
    ).filter(
        (Q(status__in=COMPLETED) & _during("completed_at", start, end))
        | (Q(status=Status.FAILED) & _during("failed_at", start, end))
        | (Q(status=Status.CANCELLED) & _during("cancelled_at", start, end))
    )
    # A measured terminal run supersedes its linked hours even across period boundaries.
    logs = MachineUsageEntry.objects.filter(machine_id=OuterRef("pk")).filter(
        _during("created_at", start, end),
    ).exclude(
        service_request__assigned_machine_id=F("machine_id"),
        service_request__makerspace_id=F("machine__makerspace_id"),
        service_request__status__in=RUN_STATUS, service_request__actual_minutes__gt=0,
    )
    minutes = runs.order_by().values("assigned_machine_id").annotate(total=Sum("actual_minutes")).values("total")
    hours = logs.order_by().values("machine_id").annotate(total=Sum("hours")).values("total")
    decimal = DecimalField(max_digits=24, decimal_places=0)
    zero = Value(Decimal("0"))
    run_hours = Coalesce(Cast(Subquery(minutes), output_field=decimal), zero) / Value(Decimal("60"))
    return queryset.annotate(usage_total=Round(Coalesce(Subquery(hours), zero) + run_hours, precision=2))


def machine_usage_total(machine):
    machines = Machine.objects.filter(pk=machine.pk, makerspace_id=machine.makerspace_id)
    return annotate_machine_usage(machines).values_list("usage_total", flat=True).get()
