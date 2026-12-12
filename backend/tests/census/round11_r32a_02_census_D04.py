"""Round 32A shard 02 (decisions 627, 760, 1016): tenant report builders that bucket by the space's LOCAL day, on ``round11_r10_world.bucketed``.

One source row is stored at ``start - 1us``, ``start``, ``end - 1us`` and ``end`` of the New York scenario day (the ``timezone.now`` clock
is frozen on each instant, so ``auto_now_add`` columns of append-only tables are stamped by it); the REAL builder is called and the day
labels must be the local days -1 / 0 / 0 / +1 (never the UTC date), a ``(start, end)`` range keeps only ``[start, end)``.

* ``reports_communications._push``                      ``PushDeliveryAttempt.created_at`` (staff push ledger)
* ``reports_mobile_auth.build_mobile_auth``             ``AuditLog.created_at`` of a device login
* ``reports_mobile_devices.build_mobile_devices``       ``PushDevice.created_at`` (``push_registrations``)
* ``reports_machine_usage_v2.usage_facts``              ``Booking.starts_at`` of a confirmed machine booking (``booked`` measure)
* ``reports_j_devices.build_device_health``             ``DeviceCommand.created_at`` per device
* ``reports_j_health.build_module_operational_health``  ``ReportDelivery.created_at`` (``report_delivery`` cohort)
"""
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r10_06_census_D04 import _booked, _facts_call
from tests.census.round11_r10_world_census_D04 import bucketed_case
from tests.census.round11_r5_world_census_D04 import make
from tests.census.round11_r8_05_census_D04 import _attempt
from tests.census.scenarios_census_D04 import key


def _pushed(tenant, value):
    return _attempt(tenant, value, status="sent", lease_until=None)


def _push_call(invoke, tenant, date_range, grain):
    return invoke(tenant.space, grain, date_range)


def _push_rows(rows):
    return [(row["period"], row["triggered_count"]) for row in rows]


def _new_device(tenant):
    from apps.devices.models import Device
    return fill(Device, tenant.ctx, makerspace=tenant.space, kind="printer", name="r32a")


def _command(tenant, value):
    from apps.devices.models_commands import DeviceCommand
    device = _new_device(tenant)
    return DeviceCommand.objects.create(makerspace=tenant.space, device=device, device_key_version=1, created_at=value)


def _delivery(tenant, value):
    from apps.operations.models_report_schedules import ReportDelivery, ReportSchedule
    schedule = fill(ReportSchedule, tenant.ctx, makerspace=tenant.space, report_key="r32a", next_run_at=value)
    return fill(ReportDelivery, tenant.ctx, schedule=schedule, status="sent")


def _mobile_device(tenant, value):
    from tests.census.round11_r8_05_census_D04 import _device
    return _device(tenant)


def _periods(result, field, weight, **where):
    return [(row[field], row[weight]) for row in result.records if all(row.get(name) == wanted for name, wanted in where.items())]


_PUSH = key("operations.reports_communications", "_push")
_AUTH = key("operations.reports_mobile_auth", "build_mobile_auth")
_DEVICES = key("operations.reports_mobile_devices", "build_mobile_devices")
_FACTS = key("operations.reports_machine_usage_v2", "usage_facts")
_HEALTH = key("operations.reports_j_devices", "build_device_health")
_MODULE = key("operations.reports_j_health", "build_module_operational_health")
CASES = {
    _PUSH: bucketed_case(_PUSH, _pushed, _push_rows, call=_push_call),
    _AUTH: bucketed_case(_AUTH, make("apps.audit.models.AuditLog", "created_at", action="auth.device_login_succeeded"),
                         lambda result: _periods(result, "period", "count")),
    _DEVICES: bucketed_case(_DEVICES, _mobile_device, lambda result: _periods(result, "period", "count", metric="push_registrations")),
    _FACTS: bucketed_case(_FACTS, _booked, lambda rows: [(row["period"], 1) for row in rows if row["measure"] == "booked"], call=_facts_call),
    _HEALTH: bucketed_case(_HEALTH, _command, lambda result: [(row["period"], row["commands"]) for row in result.records if row["commands"]]),
    _MODULE: bucketed_case(_MODULE, _delivery, lambda result: _periods(result, "period", "activity_count", delivery_kind="report_delivery")),
}
DATABASE_CASES = set(CASES)
