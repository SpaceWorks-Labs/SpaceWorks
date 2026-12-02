"""Final integration (decision 1109): reviewed D03 exemptions for the explicit tracking-mode conversion (decision 1091).

Each reason is a premise read from `apps/inventory/tracking_conversion.py`; a change to the function moves its fingerprint and
re-opens the site."""
_TAG = ("unit tags are `<product pk>-NNNN`, read after the caller holds the product (the locked row of convert_tracking_mode, "
        "the row the same transaction just created for the importer and the product serializer, or the select_for_update row of "
        "procurement.services), and uniq_asset_tag_per_makerspace turns any residual duplicate into an IntegrityError, never a duplicate row")
EXEMPTIONS = {
    'apps/inventory/tracking_conversion.py::add_units::bulk_create#1': (
        '1f09873490ee6b640279fdebf30525f889c2ef2a88008128066f41a08d36d578',
        'add_units runs only on a product the caller already holds in its transaction: ' + _TAG),
    'apps/inventory/tracking_conversion.py::_to_individual::save#1': (
        'ce682d57a1849e4b0e3708cbc675b819b3240723843d009c54eb899368bb727d',
        'the product is the `locked` row of convert_tracking_mode (InventoryProduct.select_for_update inside transaction.atomic after '
        'require_module_locked), the writer is called only from there, and update_fields is tracking_mode and updated_at'),
    'apps/inventory/tracking_conversion.py::_to_quantity::save#1': (
        '3f2abca0acb82061b642105a5ebe35f46feef06e18d78a8361bfc4f8cb2b6b65',
        'the units are loaded InventoryAsset.select_for_update under the locked product of convert_tracking_mode; each is retired '
        '(never deleted) with update_fields status and updated_at, after its active QR codes are revoked through revoke_qr_code'),
    'apps/inventory/tracking_conversion.py::_to_quantity::save_stock_change#1': (
        '3f2abca0acb82061b642105a5ebe35f46feef06e18d78a8361bfc4f8cb2b6b65',
        'the product is the locked row of convert_tracking_mode and the buckets are rewritten only through the availability '
        'module save_stock_change from the count of the just-locked unit rows (the availability module stays the owner of quantity math)'),
}
