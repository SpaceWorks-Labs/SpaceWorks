"""Scalar witnesses: explicit calendars, future skew and monotonic deadlines.

Contracts are age.py::validate_dob, AchievementSerializer.validate_achieved_on,
services_adapter_status._moment, runner._check_deadline and require_openable.
Decision 575 requires executable regressions after the owning product fixes.
"""
from datetime import timedelta

from django.test import override_settings
from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.renewal_cases_census_D04 import plan_for
from tests.census.scenarios_census_D04 import EDGE, key


def dob(case, patch):
    from apps.accounts.saved_details import age

    for value in (case.date - timedelta(days=1), case.date):
        for encoded in (value, value.isoformat()):
            yield Probe({"value": encoded, "today": case.date}, value)
    yield Probe({"value": case.date + timedelta(days=1), "today": case.date},
                error=ValueError, attributes={"args": ("Birth date cannot be in the future.",)})
    # At these literal UTC instants Honolulu is still on case.date. The host
    # calendar and active request timezone must not replace the platform zone.
    patch.setattr(age.timezone, "now", lambda: case.now)
    with override_settings(TIME_ZONE="Pacific/Honolulu"), age.timezone.override("Asia/Tokyo"):
        yield Probe({"value": case.date}, case.date)
        yield Probe({"value": case.date + timedelta(days=1)}, error=ValueError,
                    attributes={"args": ("Birth date cannot be in the future.",)})


def achievement(case, patch):
    from apps.makerspaces import account_profile_children_views as module

    serializer = module.AchievementSerializer(context={"makerspace": case.space()})
    start, end = case.bounds
    for at, day in ((start - EDGE, case.date - timedelta(days=1)), (start, case.date),
                    (end - EDGE, case.date), (end, case.date + timedelta(days=1))):
        patch.setattr(module.timezone, "now", lambda: at)
        yield Probe({"self": serializer, "value": day}, day)
        yield Probe({"self": serializer, "value": None}, None)
        yield Probe({"self": serializer, "value": day + timedelta(days=1)},
                    error=ValidationError, status=400, codes=["invalid"])
    serializer = module.AchievementSerializer(context={})
    patch.setattr(module.timezone, "now", lambda: case.now)
    with override_settings(TIME_ZONE="Pacific/Honolulu"), module.timezone.override("Asia/Tokyo"):
        yield Probe({"self": serializer, "value": case.date}, case.date)
        yield Probe({"self": serializer, "value": case.date + timedelta(days=1)},
                    error=ValidationError, status=400, codes=["invalid"])


def device_moment(case, patch):
    from apps.devices.services_adapter_core import AdapterError

    limit = case.now + timedelta(seconds=300)
    for value in (case.now - EDGE, case.now, limit - EDGE, limit):
        yield Probe({"epoch": value.timestamp(), "now": case.now}, value)
    yield Probe({"epoch": (limit + EDGE).timestamp(), "now": case.now}, error=AdapterError,
                status=400, codes={"detail": "observed_in_future", "code": "observed_in_future"})


def export_deadline(case, patch):
    from apps.data_export.runner import ExportDeadlineExceeded

    deadline = case.now.timestamp()
    for delta in (-1, 0, 1):
        values = {"path": "inventory.jsonl", "count": 17, "deadline": deadline,
                  "monotonic": lambda: deadline + delta}
        if delta < 0:
            yield Probe(values)
        else:
            yield Probe(values, error=ExportDeadlineExceeded,
                        attributes={"dataset": "inventory.jsonl", "rows_completed": 17})


def openable(case, patch):
    plan = plan_for(case)
    plan.plan_type = "fixed_end"
    end = case.bounds[1]
    yield Probe({"plan": plan, "starts_at": end - EDGE})
    for at in (end, end + EDGE):
        yield Probe({"plan": plan, "starts_at": at}, error=ValidationError,
                    status=400, codes={"plan_id": "invalid"})


CASES = {operation: point_adapter(operation, witnesses) for operation, witnesses in (
    (key("accounts.saved_details.age", "validate_dob"), dob),
    (key("makerspaces.account_profile_children_views", "AchievementSerializer.validate_achieved_on"), achievement),
    (key("devices.services_adapter_status", "_moment"), device_moment),
    (key("data_export.runner", "_check_deadline"), export_deadline),
    (key("makerspaces.membership_plan_types", "require_openable"), openable),
)}
