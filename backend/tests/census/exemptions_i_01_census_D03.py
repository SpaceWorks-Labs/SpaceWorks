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
    # 1290 sweep: re-pin unit retirement; reviewed guard still holds at apps/inventory/tracking_conversion.py:63 (InventoryAsset row locks)
    'apps/inventory/tracking_conversion.py::_to_quantity::save#1': (
        'ccfbe6c63d95fe3f9b974d696660496cb4b62f4b8085a57ff4cad29826472a0b',
        'convert_tracking_mode holds the product row lock at apps/inventory/tracking_conversion.py:81. _to_quantity locks the live unit rows, revokes active QR codes, then retires each unit while those locks are held (apps/inventory/tracking_conversion.py:63)'),
    # 1290 sweep: remove old stock-write site; reviewed guard still holds at apps/inventory/tracking_conversion.py:81 (InventoryProduct row lock held through the moved write)
    # 1290 sweep: move stock-write proof to the availability helper; reviewed guard still holds at apps/inventory/tracking_conversion.py:81 (caller-held InventoryProduct row lock)
    'apps/inventory/availability_assets.py::restore_quantity_tracking::save_stock_change#1': (
        '3eeb41358ad17659858f552318d34742d3ef855193c0fc960d74cfecd2d9cda5',
        "The sole caller passes the locked product through _to_quantity at apps/inventory/tracking_conversion.py:93 and invokes the availability helper at apps/inventory/tracking_conversion.py:71 after retiring the locked units. The helper saves at apps/inventory/availability_assets.py:67, writing tracking mode and rebuilding the buckets from the retired unit count when units existed, all under the caller's product row lock (apps/inventory/tracking_conversion.py:81)"),
}
