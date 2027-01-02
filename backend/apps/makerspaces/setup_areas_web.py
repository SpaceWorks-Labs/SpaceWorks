"""The setup wizard's eight areas (persona-fx-setup F1, decision 2122): the installer's bundles, chosen on the web.

A new space gets exactly what the installer gives for the same areas. A space that already made a choice keeps it: only an
area ticked now switches its modules and features on, and only an area unticked now is switched off. Data always stays.
"""
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import APIException, PermissionDenied

from apps.audit import services as audit
from apps.core.lock_order import enter_pii_fence, lock_makerspace

from .module_aliases import canonical_module_keys
from .module_registry import BY_KEY, core_module_keys, module_available, with_dependencies
from .module_switch_authority import may_install
from .setup_area_application import SettingsCreatedDuringLock, apply_areas
from .setup_areas import ALWAYS_MODULES, AREAS, active_areas, modules_for
from .setup_first_time import is_new

ACTION = "makerspace.setup_areas_applied"


class AreasChanged(APIException):
    """Somebody switched an area on or off after the sender read the list (persona-fx-setup-r3 F2)."""

    status_code = 409
    default_code = "stale_version"

    def __init__(self):
        super().__init__({"code": "stale_version", "detail": gettext(
            "Someone changed the areas while you were choosing. Check the list as it is now, then save again.")},
            "stale_version")


def _optional(area):
    return [key for key in AREAS[area] if key not in core_module_keys()]


def _missing(space, area):
    """Shipped modules of this area that the space does not have yet."""
    installed = set(canonical_module_keys(space.enabled_modules))
    return [key for key in _optional(area) if key not in installed and module_available(key)]


def area_rows(actor, space):
    """Areas this deployment ships, whether each is on, and whether only the platform administrator may add it."""
    active = active_areas(space)
    # Also what ``save_areas`` compares ``shown`` with: the areas listed as on.
    return [{"key": key, "on": active[key],
             "needs_administrator": not active[key] and any(not may_install(actor, space, module) for module in _missing(space, key))}
            for key in AREAS if any(module_available(module) for module in _optional(key))]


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


def save_areas(actor, space, areas, *, shown=None):
    """``shown``: the areas that were on in the list this choice was made from; None is not checked."""
    while True:
        try:
            with transaction.atomic():
                # Locked first: of two first choices at the same moment, the second one finds a space that has chosen.
                enter_pii_fence((space.pk,))
                space = lock_makerspace(space.pk, role="write", no_key=True)
                if shown is not None and set(shown) != {row["key"] for row in area_rows(actor, space) if row["on"]}:
                    raise AreasChanged()
                answers = web_answers(actor, space, areas, new=is_new(space))
                space = apply_areas(actor, space, answers)
                audit.record(actor, "makerspace.setup_areas_applied", makerspace=space, target=space,
                             meta={"areas": answers["areas"]})
                return space
        except SettingsCreatedDuringLock:
            continue  # atomic() released the lock; the settings row exists now.
