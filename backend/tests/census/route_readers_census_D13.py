"""Read-route families with known fixtures and independently declared response shapes."""
# file, actual reader, upstream, URL name, URL subject, response shape
ROUTE_READERS = (
    ('views_inventory_products', 'InventoryListCreateView.get_queryset', 'public_inventory',
     'admin-inventory', 'space', 'paged_product'),
    ('views_inventory_products', 'InventoryDetailView.get_object', 'public_inventory',
     'admin-inventory-detail', 'product', 'product'),
    ('views_categories', 'CategoryListCreateView.get_queryset', 'public_inventory',
     'admin-categories', 'space', 'paged_category'),
    ('views_categories', 'CategoryDetailView.get_object', 'public_inventory',
     'admin-category-detail', 'category', 'category'),
    ('views_assets', 'InventoryAssetListView.get_queryset', 'public_inventory',
     'admin-inventory-assets', 'product', 'paged_asset'),
    ('views_assets', 'InventoryAssetListView.get_queryset', 'asset_units',
     'admin-inventory-assets', 'product', 'paged_asset'),
    ('views_membership_plans', '_gated_makerspace', 'membership',
     'admin-membership-plans', 'space', 'list_plan'),
)


def route_proofs():
    return {('apps/admin_api/' + file + '.py', function, upstream):
            'tests/census/test_connections_census_D13_read_routes.py::test_generated_staff_read_route'
            for file, function, upstream, _, _, _ in ROUTE_READERS}
