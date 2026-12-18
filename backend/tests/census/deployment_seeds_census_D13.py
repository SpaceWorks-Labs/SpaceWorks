"""Seeds that reach each deployment-availability read in the setup/admin writers (round 8, group 1).

Pure registry functions, shared by the parent test (to decide which keys are N/A) and the child process
(to drive the real writers). No Django DB access: only registry and completion data.
"""
from functools import lru_cache

APPLY = ("apps/makerspaces/setup_area_application.py", "apply_areas")
FORM = ("apps/makerspaces/admin_capabilities.py", "MakerspaceAdminForm.clean_capabilities")
WRITERS = (APPLY, FORM)


def apply_areas_keys():
    """`wanted` for the widest answer: every area, nothing left out. Any module outside it is never read."""
    from apps.makerspaces.setup_areas import AREAS, modules_for
    return frozenset(modules_for(set(AREAS)))


@lru_cache(maxsize=None)
def form_seed(key):
    """A single ticked module or feature whose completion ADDS `key`, found by the real completion rules."""
    from apps.makerspaces.admin_capability_completion import FEATURES, complete_selection
    from apps.makerspaces.module_registry import MODULES, core_module_keys
    before = sorted(core_module_keys())
    for module in MODULES:
        if module.key != key and key in complete_selection(before, [module.key], [], []).added:
            return ("module", module.key)
    for feature in sorted(FEATURES):
        if key in complete_selection(before, [], [feature], []).added:
            return ("feature", feature)
    return None


def reachable(function, key):
    if function == APPLY[1]:
        return key in apply_areas_keys()
    return form_seed(key) is not None
