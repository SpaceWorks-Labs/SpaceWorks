"""Round 27, lane 5 (`r25h`): the four refusal-order readers Codex added behind `before=` hooks (decision 593).

A local staff member who holds standing in the space but not the action is refused 403 AFTER the surface's switch has
had its say: `gate_local_action(..., before=hook)` / `deny_local(..., before=hook)` run the hook (a module or capability
read) first, so a switched-off surface answers its typed 404 (`module_disabled` / `capability_disabled`) and only a
switched-on surface lets the 403 through. The superadmin settings client cannot reach these lines (a global actor is never
refused), so each case drives the REAL routed view as a `made_staff` person with the role the 593 tests name as denied:

* `r25h_needs_fix_shelf`: `NeedsFixShelfListView.get_queryset` line 49 (`require_module(space, "public_inventory")`), reached
  by an ALLOWED inventory manager once `gate_local_action` has passed. On: 200. Off: the typed refusal.
* `r25h_needs_fix_hook`: `_require_inventory` (the `before=` hook of the needs-fix POST gate) as a machine manager. On: 403.
* `r25h_reorder_hook`: `reorder_views._makerspace.before_refusal` line 36 (`require_capability(space, INVENTORY_TOBUY)`) on
  the draft POST, as a machine manager. On: 403.
* `r25h_refill_hook`: `ToBuyRefillConsumableView.post.before_refusal` line 111 (`require_module(.., "machines")`) as an
  inventory manager (no `manage_machines`, no source-machine authority). On: 403.

Each case asserts the exact status of the reached phases (403 for the refused role, 200 for the allowed one), so "the
switch answers before the standing-without-action 403 and the 403 when on" is shown, not assumed. Registered through
`r14_cases_census_D13.lane_modules()` (glob over `r25_cases_*_census_D13.py`); no gap JSON is hand-edited. Django is lazy.
"""
from tests.census.r15_support_census_D13 import seed_inventory
from tests.census.r17_support_census_D13 import D, made_staff, reached_or_refused
from tests.census.r25_c_support_census_D13 import made_hardware_tobuy

ADMIN = 'apps/admin_api/views_needs_fix.py'
REORDER = 'apps/inventory/reorder_views.py'
MOVE = 'apps/procurement/views_move.py'
TOBUY = ('inventory.tobuy', 'machines.tobuy')


def _seed(role, *seeds):
    def seed(space):
        for extra in seeds:
            extra(space)
        made_staff(space, role)
        from tests.return_helpers import authenticated_client
        space._d13_r25h_client = authenticated_client(space._d13_staff)
    return seed


def _routed(method, route, expected, args=lambda space: (space.pk,), data=lambda space: {}):
    """'refused' for the typed switch refusal of `key`; any other answer must be exactly `expected`."""
    def call(space, key):
        from django.urls import reverse
        from tests.census.r15_support_census_D13 import _refusal
        client = space._d13_r25h_client
        response = getattr(client, method)(reverse(route, args=args(space)), data(space), format='json')
        if response.status_code == 404 and _refusal(getattr(response, 'data', None), key):
            return 'refused'
        assert response.status_code == expected, (route, key, response.status_code, getattr(response, 'data', None))
        return 'reached'
    return call


def _product(space):
    from apps.inventory.models import InventoryProduct
    return InventoryProduct.objects.get(makerspace=space)


CASES = {
    'r25h_needs_fix_shelf': D(
        (ADMIN, 'NeedsFixShelfListView.get_queryset'), ('public_inventory',),
        _routed('get', 'admin-needs-fix-shelf', 200, args=lambda space: (), data=lambda space: {'makerspace': space.pk}),
        reached_or_refused, modules=('asset_units',), seed=_seed('inventory_manager', seed_inventory)),
    'r25h_needs_fix_hook': D(
        (ADMIN, '_require_inventory'), ('public_inventory',),
        _routed('post', 'admin-needs-fix-action', 403, args=lambda space: (_product(space).pk,),
                data=lambda space: {'quantity': 1, 'action': 'repair'}),
        reached_or_refused, modules=('asset_units',), seed=_seed('machine_manager', seed_inventory)),
    'r25h_reorder_hook': D(
        (REORDER, '_makerspace.before_refusal'), ('feature:inventory.tobuy',),
        _routed('post', 'admin-reorder-draft', 403, data=lambda space: {'product_id': _product(space).pk}),
        reached_or_refused, modules=('public_inventory', 'asset_units'), seed=_seed('machine_manager', seed_inventory)),
    'r25h_refill_hook': D(
        (MOVE, 'ToBuyRefillConsumableView.post.before_refusal'), ('machines',),
        _routed('post', 'procurement:to-buy-refill-consumable', 403, args=lambda space: (space._d13_r25c_tobuy.pk,),
                data=lambda space: {'amount': '7.000'}),
        reached_or_refused, features=TOBUY, seed=_seed('inventory_manager', made_hardware_tobuy)),
}
