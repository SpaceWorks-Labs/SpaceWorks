"""The setup wizard's eight areas (persona-fx-setup F1, decision 2122): the installer's bundles, chosen on the web.

A new space gets exactly what the installer gives for the same areas. A space that already made a choice keeps it: only an
area ticked now switches its modules and features on, and only an area unticked now is switched off. Data always stays.
"""
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import PermissionDenied

from apps.audit import services as audit
from apps.audit.models import AuditLog

from .module_aliases import canonical_module_keys
from .module_registry import BY_KEY, core_module_keys, module_available, with_dependencies
from .module_switch_authority import may_install
from .setup_area_application import SettingsCreatedDuringLock, apply_areas
from .setup_areas import ALWAYS_MODULES, AREAS, active_areas, modules_for

ACTION = "makerspace.setup_areas_applied"


def _optional(area):
    return [key for key in AREAS[area] if key not in core_module_keys()]


def _missing(space, area):
    """Shipped modules of this area that the space does not have yet."""
    installed = set(canonical_module_keys(space.enabled_modules))
    return [key for key in _optional(area) if key not in installed and module_available(key)]


def area_rows(actor, space):
    """Areas this deployment ships, whether each is on, and whether only the platform administrator may add it."""
    active = active_areas(space)
    return [{"key": key, "on": active[key],
             "needs_administrator": not active[key] and any(not may_install(actor, space, module) for module in _missing(space, key))}
            for key in AREAS if any(module_available(module) for module in _optional(key))]


def is_new(space):
    """Nobody has chosen modules here, and nothing has been lent or sold that a preset could change."""
    from apps.hardware_requests.models import HardwareRequest
    from .models_membership_plans import MembershipPlan
    return not (AuditLog.objects.filter(makerspace=space, action__in=("makerspace.capabilities_changed", ACTION)).exists()
                or HardwareRequest.objects.filter(makerspace=space).exists()
                or MembershipPlan.objects.filter(makerspace=space).exists())


def web_answers(actor, space, areas, *, new):
    """The installer's answers for this choice, without anything this person may not install."""
    active, chosen = active_areas(space), set(areas)
    added = sorted(area for area in chosen if not active[area])
    for area in added:
        if any(not may_install(actor, space, module) for module in _missing(space, area)):
            raise PermissionDenied({"code": "module_install_superadmin_only", "detail": gettext(
                "This area has a usage limit on this platform; ask the platform administrator to switch it on.")})
    installed = set(canonical_module_keys(space.enabled_modules))
    wanted = modules_for(chosen) - core_module_keys()
    # What an area names but this deployment does not ship, or only the administrator may add (email), is left out.
    without = {key for key in wanted - installed if not module_available(key) or (
        key in ALWAYS_MODULES - {"member_accounts"} and not may_install(actor, space, key))}
    if new:
        return {"areas": sorted(chosen), "without": sorted(without)}
    # A module switched off inside an area that was already on stays off.
    without |= {key for area in chosen - set(added) for key in _missing(space, area)} - modules_for(added)
    # Only an area unticked now loses its modules. The shop, SMS and the like belong to no area and stay, unless what they need goes.
    unticked = {key for area in AREAS if active[area] and area not in chosen for key in AREAS[area]} - wanted
    keep = (installed & BY_KEY.keys()) - core_module_keys() - unticked
    keep = {key for key in keep if not with_dependencies({key}) & unticked}
    return {"areas": sorted(chosen), "without": sorted(without - keep), "keep": sorted(keep), "configure_areas": added}


def save_areas(actor, space, areas):
    answers = web_answers(actor, space, areas, new=is_new(space))
    while True:
        try:
            with transaction.atomic():
                space = apply_areas(actor, space, answers)
                audit.record(actor, "makerspace.setup_areas_applied", makerspace=space, target=space,
                             meta={"areas": answers["areas"]})
                return space
        except SettingsCreatedDuringLock:
            continue  # atomic() released the lock; the settings row exists now.
