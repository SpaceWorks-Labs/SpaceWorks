"""Narrow log-confirmed regressions; fixture and write guards stay ordinary red."""
from contextlib import contextmanager

import pytest

from tests.census.inventory_census_D07 import answer


class OperatorConcealmentDefect(AssertionError):
    """Foreign existing user leaks through a global lookup before input handling."""


class ConsumableConcealmentDefect(AssertionError):
    """Foreign/missing consumables produce a list-shaped 400, not canonical 404."""


CONSUMABLE_ROUTES = {("admin-machine-consumable-detail", "DELETE"), ("admin-machine-consumption-log", "POST")}

# Only confirmed product behavior belongs here. Missing coverage/fixtures remain
# ordinary assertions and may never acquire an entry to make a run green.
DEFECTS = {
    "CENSUS-D07-2": {
        "source": "apps/admin_api/serializers_inventory_products.py:38",
        "fix": "Resolve box/category within RBAC scope and translate foreign/absent relation resolution to NotFound; keep other validation.",
    },
    "CENSUS-D07-3": {
        "source": "apps/admin_api/views_inventory_products.py:122",
        "fix": "Resolve the product within safe tenant visibility then require VIEW_INVENTORY, retaining foreign 404 and local missing-action 403.",
    },
    "CENSUS-D07-4": {
        "source": "apps/admin_api/serializers_inventory_assets.py:105",
        "fix": "Scope box resolution to the authorized asset makerspace and return identical foreign/missing NotFound; preserve null/state rules.",
    },
    "CENSUS-D07-6": {
        "source": "apps/admin_api/views_machine_operators.py:84",
        "fix": "Resolve the user within the authorized machine membership/operator scope before validation/removal; identical foreign/missing NotFound.",
    },
    "CENSUS-D07-7": {
        "source": "apps/machines/services_consumables.py:126",
        "fix": "At lines 126 and 157 raise NotFound for absent/foreign machine-scoped consumables; preserve machine authority, locks and quantity validation.",
    },
}


def object_marks(op, selector):
    if (op.bare_name, selector) == ("admin-machine-operator-detail", "user_pk") and op.method == "DELETE":  # PATCH is fixed
        return [pytest.mark.xfail(strict=True, raises=OperatorConcealmentDefect,
                reason="CENSUS-D07-6: operator detail globally resolves a foreign user (481/494)")]
    if selector == "cid" and (op.bare_name, op.method) in CONSUMABLE_ROUTES:
        return [pytest.mark.xfail(strict=True, raises=ConsumableConcealmentDefect,
                reason="CENSUS-D07-7: services_consumables.py:126,157 must raise NotFound for foreign/missing scoped consumables (481/494)")]
    return []


@contextmanager
def operator_refusals(op, selector, responses):
    try:
        yield
    except AssertionError as error:
        if (op.bare_name, selector) == ("admin-machine-operator-detail", "user_pk"):
            if answer(responses[1]) != (404, "not_found") or set(responses[1].data) != {"detail", "code"}:
                raise
            if op.method == "DELETE" and answer(responses[0]) == (204, None) and responses[0].data is None:
                raise OperatorConcealmentDefect(str(error)) from error
            if op.method == "PATCH" and answer(responses[0]) == (400, None):
                data = responses[0].data
                # R3 observed access_level/invalid; correcting the local enum
                # reaches services.assign_operator's user/invalid branch (:115).
                # Both follow the same global User lookup (:84), before scoping.
                if isinstance(data, dict) and set(data) in ({"access_level"}, {"user"}):
                    values = next(iter(data.values()))
                    # DRF preserves scalar ErrorDetail values from service
                    # ValidationError dictionaries (r4 PATCH), unlike lists
                    # emitted by serializer field validation (r3 PATCH).
                    values = values if isinstance(values, list) else [values]
                    if len(values) == 1 and getattr(values[0], "code", None) == "invalid":
                        raise OperatorConcealmentDefect(str(error)) from error
        raise


@contextmanager
def consumable_refusals(op, selector, responses):
    try:
        yield
    except AssertionError as error:
        if selector == "cid" and (op.bare_name, op.method) in CONSUMABLE_ROUTES:
            if all(answer(response) == (400, None) and isinstance(response.data, list)
                   and len(response.data) == 1 and getattr(response.data[0], "code", None) == "invalid"
                   and str(response.data[0]) == "Consumable is not linked to this machine."
                   for response in responses) and responses[0].data == responses[1].data:
                raise ConsumableConcealmentDefect(str(error)) from error
        raise

