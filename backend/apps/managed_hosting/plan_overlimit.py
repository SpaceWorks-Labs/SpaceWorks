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


def over_limit_summary(plan):
    rows = []
    assignments = (SpacePlanAssignment.objects.filter(plan=plan).select_related("makerspace").order_by("makerspace_id"))
    for assignment in assignments[:MAX_SPACES]:
        space = assignment.makerspace
        over = [{"key": r["key"], "label": r["label"], "used": r["used"], "limit": r["limit"]}
                for r in plan_usage(space)["resources"]
                if r["unit"] != "amount" and r["used"] is not None and r["limit"] is not None and r["used"] > r["limit"]]
        modules = disallowed_modules(space, canonical_module_keys(space.enabled_modules or []))
        if over or modules:
            rows.append({"makerspace_id": space.pk, "name": space.name, "resources": over,
                         "disallowed_modules": modules})
    return rows
