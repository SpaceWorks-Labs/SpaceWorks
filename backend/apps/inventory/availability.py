from apps.inventory.availability_assets import (
    ASSET_QUANTITY_BUCKETS,
    ASSET_QUANTITY_FIELDS,
    move_asset_status,
    return_loaned_assets,
    reconcile_individual_product_from_assets,
    retire_individual_asset,
    restore_quantity_tracking,
)
from apps.inventory.availability_quantities import (
    adjust_quantities,
    apply_stocktake_delta,
    consume_available,
    issue_available,
    return_to_available,
    transfer_available_quantity,
)
from apps.inventory.availability_quarantine import settle_report_line, settle_report_quantity
from apps.inventory.availability_returns import return_self_checkout_items
from apps.inventory.availability_requests import (
    REJECT_DAMAGED,
    REJECT_NEEDS_FIX,
    REJECT_REMOVE,
    assert_individual_assets_available,
    issue_items,
    move_available_to_needs_fix,
    repair_from_needs_fix,
    request_issue_lines,
    reserve_for_request,
    return_items,
    scrap_from_needs_fix,
)
from apps.inventory.availability_types import InsufficientStock, UnitOwnedStock, UnitReserved  # noqa: F401
from apps.inventory.availability_reservations import (
    hold_for_waitlist, release_request_reservation, release_waitlist_hold,
)
from apps.inventory.availability_loan_limits import (
    borrower_allowance, enforce_borrow_limits, enforce_request_borrow_limits,
    enforce_product_borrow_limits, enforce_submission_borrow_limits,
    outstanding_request_items,
)
from apps.inventory.availability_window import window_availability  # noqa: F401 -- decision 221b
from apps.inventory.availability_projections import (  # noqa: F401 -- read-only projections for events
    outstanding_units, request_stock_warnings, stock_warnings,
)
from apps.inventory.availability_shop import (  # noqa: E402,F401 -- release 2 L22: shop stock
    OutOfStock, adjust as adjust_shop_stock, hold_for_checkout as hold_shop_checkout,
    release_hold as release_shop_hold, restock as restock_shop, return_to_stock as return_shop_stock,
    sell as sell_shop_stock, sellable as shop_sellable, stock_units as shop_stock_units,
)
