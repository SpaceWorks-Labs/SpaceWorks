# Stocktake and transfers

## Route(s)

- `/admin/stocktake`
- `/m/:slug/admin/stocktake`
- `/admin/transfers`
- `/m/:slug/admin/transfers`

**Audience** Staff. Stocktake needs `edit_inventory`, `loans.enabled` and `stocktake`. Transfers allow `edit_inventory` or superadmin and need `loans.enabled` and `stock_transfers`. See the [console path rules](README.md#staff-console).

## What the page does

Start a stocktake and review counts or discrepancies. Transfers track stock being sent or received between spaces and show actions allowed by the transfer state. Lists show loading, no rows and failed operations.

## What changed for 1.0.0 and why

- Error views offer retry for recoverable reads so a failed fetch is distinguishable from an empty list. `a927dfaf2`

## Backend it talks to

`/admin/makerspace/:id/stocktakes` and `/admin/makerspace/:id/stock-transfers` plus their detail and action endpoints.

## Source

- [frontend/src/features/staff/panels/StocktakePanel.tsx](../../frontend/src/features/staff/panels/StocktakePanel.tsx)
- [frontend/src/features/staff/panels/StockTransferPanel.tsx](../../frontend/src/features/staff/panels/StockTransferPanel.tsx)
