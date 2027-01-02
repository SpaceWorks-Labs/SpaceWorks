"""Shared COMP-1 world: one space with the operational capabilities on, and its fixed-role staff."""
from apps.machines.models import Machine
from tests.fixed_roles.helpers import staff_account
from tests.machines.certification_helpers import _machine_type
from tests.return_helpers import make_space

MODULES = {"machines", "staff_admin", "presence", "membership", "stock_transfers", "notifications", "bookings"}
FEATURES = {"machines.maintenance", "safety.incidents", "machines.tobuy", "inventory.tobuy", "machines.supervised_sessions",
            "membership.volunteer_credit", "finance.donations", "membership.day_passes", "machines.warranty",
            "inventory.maintenance", "loans.enabled"}


def world(slug, features=FEATURES):
    space = make_space(slug)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | MODULES)
    # Features absent from `features` are switched OFF even when the space defaults them on.
    space.enabled_features = sorted((set(space.enabled_features or []) | set(features)) - (FEATURES - set(features)))
    space.save(update_fields=["enabled_modules", "enabled_features"])
    kind = _machine_type(space)
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Laser 1")
    return space, kind, machine, staff_account(space, f"{slug}-sm", "space_manager"), staff_account(space, f"{slug}-m", "member")
