"""Shared world builders for the D15 job-flow notice proofs (machines.job / machines.service envelopes)."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.integrations.models_contract import NotificationEnvelope
from apps.machines import role_scope
from apps.machines.models import MachineServiceRequest, MakerspaceMachineTypePricing
from apps.machines.service_workflow import complete, start
from tests.machines.eta_helpers import approved


def priced(w, rate="2.00", flat="5.00"):
    """A priced type (per minute): jobs then need a quote (#142 OQ-2). Same recipe as test_job_flow."""
    MakerspaceMachineTypePricing.objects.create(makerspace=w.space, machine_type=w.kind, rate_per_unit=Decimal(rate),
                                                flat_fee=Decimal(flat), payment_enabled=True)
    config = dict(w.kind.capability_config or {}, metering_unit="minutes", requires_booking=False)
    type(w.kind).objects.filter(pk=w.kind.pk).update(capability_config=config)
    w.kind.refresh_from_db()
    return w


def heard(space, event, *, source=None, kind="machines.job"):
    """Exact recipients of one event: sorted user ids per audience (a duplicate shows up as a repeated id)."""
    rows = NotificationEnvelope.objects.filter(makerspace=space, source_kind=kind, event=event)
    if source is not None:
        rows = rows.filter(source_id=str(source))
    return {audience: sorted(rows.filter(audience=audience).values_list("recipient_id", flat=True))
            for audience in ("requester", "staff")}


def nobody():
    return {"requester": [], "staff": []}


def finished(w, member, index, *, days_ago=15):
    """An approved, run and completed job whose pickup window is `days_ago` days old."""
    row = approved(w, 10, created=-30 + index, member=member, title=f"Finished {index}")
    start(row, w.staff, role_scope.EXEMPT, machine_id=w.machines[0].pk)
    row = complete(row, w.staff, actual_minutes=10, consumptions=[])
    MachineServiceRequest.objects.filter(pk=row.pk).update(completed_at=timezone.now() - timedelta(days=days_ago))
    row.refresh_from_db()
    return row
