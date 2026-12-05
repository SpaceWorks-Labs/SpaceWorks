"""Round 16: extra cases for the shadow family (`r20_shadow_census_D13`): full valid calls whose second, locked re-check
line of the same switch only runs when the whole mutation is valid."""
from tests.census.r15_admin_census_D13 import ADMIN, _asset_pk, _http
from tests.census.r15_support_census_D13 import space_case


def seed_individual_asset(space):
    """An individual-tracked product with one available asset: the shape both asset mutations accept."""
    from apps.inventory.models import InventoryAsset, TrackingMode
    from tests.return_helpers import make_product
    product = make_product(space, 'd13-r20-individual', tracking_mode=TrackingMode.INDIVIDUAL, total_quantity=1,
                           available_quantity=1)
    InventoryAsset.objects.create(makerspace=space, product=product, asset_tag='d13-r20', status='available')


def _asset_status(space, key):
    """Shelve an available asset, repair a shelved one: each phase's valid call needs the opposite action."""
    from apps.inventory.models import InventoryAsset
    from tests.census.r15_support_census_D13 import http_gated
    shelved = InventoryAsset.objects.get(makerspace=space).status == 'maintenance'
    return http_gated(space, key, 'post', 'admin-inventory-asset-fix-status', _asset_pk(space),
                      {'action': 'repair' if shelved else 'shelve'})


CASES = {
    'r20_asset_patch': space_case(
        ADMIN + 'views_assets.py', 'InventoryAssetDetailView.patch', ('asset_units',),
        _http('patch', 'admin-inventory-asset-detail', {'notes': 'd13 r20'}, _asset_pk),
        modules=('asset_units',), seed=seed_individual_asset),
    'r20_asset_status': space_case(
        ADMIN + 'views_assets.py', 'InventoryAssetStatusActionView.post', ('asset_units',),
        _asset_status,
        modules=('asset_units',), seed=seed_individual_asset),
}
