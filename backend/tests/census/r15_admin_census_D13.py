"""Round 15: staff list scopes, email-template streams, community / invitation / inventory staff surfaces."""
from tests.census.r15_support_census_D13 import (
    actor, fresh, gated, http_gated, seed_inventory, space_case,
)

ADMIN = 'apps/admin_api/'

# require_entity: each switch is read for the entity that routes to it (entity -> key it reaches).
ENTITY_OF = {
    'request_workflow': 'requests', 'bookings': 'bookings', 'events': 'events', 'machine_service': 'machine_jobs',
    'machines': 'machines', 'feature:safety.incidents': 'incidents', 'feature:machines.sessions': 'machine_sessions',
    'feature:machines.maintenance': 'work_orders', 'feature:events.saved_views': 'event_guests',
}
# _resolve_makerspace: the stream whose module / capability is the key.
STREAM_OF = {'events': 'events', 'bookings': 'bookings', 'machines': 'maintenance', 'membership': 'membership',
             'devices': 'devices', 'feature:machines.maintenance': 'maintenance'}


def _entity(space, key):
    from apps.admin_api.staff_list_scope import require_entity
    return gated(lambda: require_entity(actor(), fresh(space), ENTITY_OF[key]), key)


def _template_stream(space, key):
    from apps.admin_api.views_email_templates_common import _resolve_makerspace
    return gated(lambda: _resolve_makerspace(actor(), space.pk, STREAM_OF[key]), key)


def _http(method, route, data=None, subject=None):
    """A routed request; `subject(space)` returns the extra path arguments (a seeded row's pk)."""
    def call(space, key):
        args = (space.pk,) if subject is None else subject(space)
        return http_gated(space, key, method, route, args, data)
    return call


def _product_pk(space):
    from apps.inventory.models import InventoryProduct
    return (InventoryProduct.objects.get(makerspace=space).pk,)


def _asset_pk(space):
    from apps.inventory.models import InventoryAsset
    return (InventoryAsset.objects.get(makerspace=space).pk,)


CASES = {
    'staff_list_entity': space_case(
        ADMIN + 'staff_list_scope.py', 'require_entity', tuple(ENTITY_OF), _entity,
        modules=('bookings', 'events', 'machines', 'machine_service'),
        features=('safety.incidents', 'machines.sessions', 'machines.maintenance', 'events.saved_views')),
    'email_template_stream': space_case(
        ADMIN + 'views_email_templates_common.py', '_resolve_makerspace', tuple(STREAM_OF), _template_stream,
        modules=('machines',), features=('machines.maintenance',)),
    'community_policy_get': space_case(ADMIN + 'views_community_minors.py', 'CommunityPolicyView.get',
                                       ('membership',), _http('get', 'admin-community-policy')),
    'community_policy_patch': space_case(ADMIN + 'views_community_minors.py', 'CommunityPolicyView.patch',
                                         ('membership',), _http('patch', 'admin-community-policy')),
    'invitation_requests': space_case(ADMIN + 'views_invitation_requests.py', 'InvitationRequestListView.get',
                                      ('membership',), _http('get', 'admin-invitation-requests')),
    'inventory_export': space_case(ADMIN + 'views_inventory_export.py', 'InventoryExportView.get',
                                   ('public_inventory',), _http('get', 'admin-inventory-export')),
    'convert_tracking_editable': space_case(ADMIN + 'views_inventory_conversion.py', '_editable_product', ('public_inventory',),
                                            _http('get', 'admin-inventory-convert-tracking', subject=_product_pk), seed=seed_inventory),
    'product_qr_history': space_case(ADMIN + 'views_qr_history.py', 'ProductQrHistoryView.get', ('public_inventory',),
                                     _http('get', 'admin-inventory-qr-history', subject=_product_pk),
                                     modules=('asset_units',), seed=seed_inventory),
    'asset_qr_history': space_case(ADMIN + 'views_qr_history.py', 'AssetQrHistoryView.get',
                                   ('public_inventory', 'asset_units'),
                                   _http('get', 'admin-inventory-asset-qr-history', subject=_asset_pk),
                                   modules=('asset_units', 'public_inventory'), seed=seed_inventory),
    'needs_fix_action': space_case(ADMIN + 'views_needs_fix.py', 'NeedsFixActionView.post', ('public_inventory',),
                                   _http('post', 'admin-needs-fix-action', subject=_product_pk),
                                   modules=('asset_units',), seed=seed_inventory),
    'asset_detail_patch': space_case(ADMIN + 'views_assets.py', 'InventoryAssetDetailView.patch',
                                     ('public_inventory',),
                                     _http('patch', 'admin-inventory-asset-detail', subject=_asset_pk),
                                     modules=('asset_units',), seed=seed_inventory),
    'asset_status_action': space_case(ADMIN + 'views_assets.py', 'InventoryAssetStatusActionView.post',
                                      ('public_inventory',),
                                      _http('post', 'admin-inventory-asset-fix-status', subject=_asset_pk),
                                      modules=('asset_units',), seed=seed_inventory),
}
