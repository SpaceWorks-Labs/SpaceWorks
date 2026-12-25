"""The term dates each previewed row will get when the person accepts (persona-fx-membership-r2 F3)."""
from datetime import timedelta

from django.utils import timezone

from apps.admin_api.bulk_import_members import present_fields
from apps.makerspaces.local_time import to_local
from apps.makerspaces.membership_import_accept import import_term
from apps.makerspaces.membership_plan_types import term_end
from apps.makerspaces.models_membership_terms import LIFETIME_ENDS_AT


def _values(item, raw, mapping, existing):
    """Plan and dates after this import: a column the file lacks keeps the stored value (decision 2357)."""
    data, record = item["data"], existing["pending"].get(item["data"]["email"])
    present = present_fields(raw, mapping)
    plan = existing["plans"].get(data["plan"].lower()) if data["plan"] else None
    starts_on, ends_on = data["starts_on"], data["ends_on"]
    if record is not None:
        plan = plan if "plan" in present else record.plan
        starts_on = starts_on if "starts_on" in present else record.starts_on
        ends_on = ends_on if "ends_on" in present else record.ends_on
    return plan, starts_on, ends_on


def add_terms(space, planned, raw_rows, mapping, existing, now=None):
    """Add `term` to each row that carries a plan and a date; `ended` when accepting would open none."""
    now = now or timezone.now()
    for item in planned:
        if item["action"] == "skip":
            continue
        plan, starts_on, ends_on = _values(item, raw_rows[item["row"] - 2], mapping, existing)
        if plan is None or not (starts_on or ends_on):
            continue
        dates = import_term(plan, space, starts_on, ends_on, now)
        if dates is None:
            item["term"] = {"starts_on": None, "ends_on": None, "ended": True}
            continue
        starts_at, ends_at = dates
        ends_at = ends_at or term_end(plan, starts_at)
        item["term"] = {
            "starts_on": to_local(space, starts_at).date().isoformat(),
            # The last day covered; a term that never ends has none.
            "ends_on": None if ends_at >= LIFETIME_ENDS_AT else to_local(space, ends_at - timedelta(seconds=1)).date().isoformat(),
            "ended": ends_at <= now,
        }
    return planned
