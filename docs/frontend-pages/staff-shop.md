# Staff shop and till

## Route(s)

- `/admin/shop`
- `/m/:slug/admin/shop`
- `/admin/shop/:view`
- `/m/:slug/admin/shop/:view`

**Audience** Staff. `view_shop`, `sell_shop`, `manage_shop` or `manage_makerspace`, with `shop`. The till and management operations require their own actions. See the [console path rules](README.md#staff-console).

## What the page does

Run the till, handle eligible orders and cash-ups, or manage the catalogue and reports. Shows pending checkout, no rows, field errors and permission refusals where appropriate.

## What changed for 1.0.0 and why

- The staff shop gained catalogue, till, order, cash-up and receipt workflows (L22). `1156385c6`
- POS and order actions use idempotency so retries do not duplicate a sale. `2d9af712e`
- The product editor now fits a phone so staff can reach its controls. `6e2b35ee4`

## Backend it talks to

Staff shop endpoints through the shop staff client, including `/admin/shop/products/:id/` for product detail.

## Source

- [frontend/src/features/staff/shop/ShopPanel.tsx](../../frontend/src/features/staff/shop/ShopPanel.tsx)
