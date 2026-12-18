"""Round 11 round-10 shard 06 (decision 832): more report builders on the ONE ``bucketed`` builder (see shard 05).

* ``reports_j_activity.build_audit_activity``     ``AuditLog.created_at`` (rows are inserted with their instant; the log is append-only)
* ``reports_machine_health.build_machine_errors``  ``MachineErrorLog.created_at`` through its machine
* ``reports_machine_facts.booking_facts``          ``Booking.starts_at`` of a confirmed machine booking; called with the space and the
  exempt scope, it yields one dict per booking whose ``period`` is the local day of ``starts_at``
"""
from datetime import timedelta

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_mm_world_census_D04 import bookable, booking, new_machine
from tests.census.round11_r10_world_census_D04 import bucketed_case
from tests.census.round11_r5_world_census_D04 import make
from tests.census.scenarios_census_D04 import key


def _error(tenant, value):
    from apps.machines.models import MachineErrorLog
    machine = new_machine(tenant.space, "err")[1]
    row = fill(MachineErrorLog, tenant.ctx, machine=machine, severity="error", message="census")
    MachineErrorLog.objects.filter(pk=row.pk).update(created_at=value)
    return row


def _booked(tenant, value):
    kind, machine = new_machine(tenant.space, "book")
    resource = bookable(tenant.space, machine, kind)
    return booking(resource, tenant.member, value, value + timedelta(minutes=30), status="confirmed")


def _facts_call(invoke, tenant, date_range, grain):
    from apps.machines.role_scope import EXEMPT
    return list(invoke(tenant.space, EXEMPT, date_range, grain))


def _facts_rows(rows):
    return [(row["period"], 1) for row in rows]


_ACTIVITY = key("operations.reports_j_activity", "build_audit_activity")
_ERRORS = key("operations.reports_machine_health", "build_machine_errors")
_FACTS = key("operations.reports_machine_facts", "booking_facts")
CASES = {
    _ACTIVITY: bucketed_case(_ACTIVITY, make("apps.audit.models.AuditLog", "created_at", action="census.reported"),
                             lambda result: [(row["period"], row["count"]) for row in result.records
                                             if str(row["period"])[:4] in ("2024", "2025")]),  # not the real-clock setup rows
    _ERRORS: bucketed_case(_ERRORS, _error, lambda result: [(row["period"], row["error_count"]) for row in result.records]),
    _FACTS: bucketed_case(_FACTS, _booked, _facts_rows, call=_facts_call),
}
DATABASE_CASES = set(CASES)
