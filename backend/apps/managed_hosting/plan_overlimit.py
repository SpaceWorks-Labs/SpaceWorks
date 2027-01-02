"""What a plan edit leaves OVER its new limits (decision 1132c).

A downgrade never fails and never touches existing rows: limits refuse only the START of something new
(``plan_limit_reached``), and ``install_module`` refuses a module the plan lacks. This summary tells the operator,
in the same response, which spaces are already above the new numbers or hold a module the plan no longer includes.
"""
from apps.makerspaces.module_aliases import canonical_module_keys

from .enforcement import disallowed_modules
from .models import SpacePlanAssignment
from .usage import plan_usage

MAX_SPACES = 50


def over_limit_summary(plan, *, full_scan=False):
    rows = []
    total = checked = 0
    assignments = SpacePlanAssignment.objects.filter(plan=plan).select_related("makerspace").order_by("makerspace_id")
    candidates = assignments.iterator(chunk_size=100) if full_scan else assignments[:MAX_SPACES]
    for assignment in candidates:
        checked += 1
        space = assignment.makerspace
        over = [{"key": r["key"], "label": r["label"], "used": r["used"], "limit": r["limit"]}
                for r in plan_usage(space)["resources"]
                if r["unit"] != "amount" and r["used"] is not None and r["limit"] is not None and r["used"] > r["limit"]]
        modules = disallowed_modules(space, canonical_module_keys(space.enabled_modules or []))
        if over or modules:
            total += 1
            if len(rows) < MAX_SPACES:
                rows.append({"makerspace_id": space.pk, "name": space.name, "resources": over,
                             "disallowed_modules": modules})
    summary = {"over_limit": rows}
    if full_scan:
        summary.update(over_limit_total=total, checked=checked)
    return summary
