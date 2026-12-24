# shop

## Owns

The shop of a space: products, variants and kits, holds and online orders, the front-desk till and cash sessions,
pickup and returns. Stock moves through `inventory` and sales are recorded in `payments`.

Entry points for other apps: the order and till services.

## Main models

`ShopVariant`, `ShopOrder`, `ShopProduct`, `ShopCashSession`, `ShopOrderLine`, `ShopCheckoutHold`, `ShopEventOffer`,
`ShopKitComponent`, `ShopOrderReturn`, `ShopSettings`, `ShopStockMovement`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspaces/{makerspace_id}/shop` | 11 | staff with `MANAGE_MEMBERS`; some routes check deeper, see the view |
| `/api/v1/public/m/{makerspace_slug}/shop` | 9 | public |
| `/api/v1/admin/shop/orders` | 8 | staff action, per route: see the view |
| `/api/v1/admin/shop/cash-sessions` | 2 | staff action, per route: see the view |
| `/api/v1/admin/shop/products` | 2 | staff action, per route: see the view |
| `/api/v1/admin/shop/variants` | 2 | staff action, per route: see the view |
| `/api/v1/member/shop/orders` | 2 | signed-in person |
| `/api/v1/member/shop` | 1 | signed-in person |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. The actions are the ones the
view itself names; a service may check more. "Public" means no sign-in; such a route may still need a signed link, a
code or a key. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `sweep_shop_task` | every minute |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `shop`.
- Switches under those modules: `shop.online`, `shop.guest_checkout`, `shop.holds`, `shop.member_prices`, `shop.tax`,
`shop.returns`, `shop.cash_up`, `shop.event_pickup`, `shop.order_limits`, `shop.public_stock`, `shop.receipts`,
`shop.reorder` and 4 more in the capability definitions of `makerspaces`.
- Settings read: none.

## Constants

Its limits: `MAX_LINES` (50), `MAX_QUANTITY` (999), `STAFF_EVENT_LIMIT` (50).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `core`, `encryption`, `events`, `evidence`, `groupings`,
`hardware_requests`, `integrations`, `inventory`, `machines`, `makerspaces`, `managed_hosting`, `operations`,
`payments`, `procurement`, `separability`, `tenant_migration`.

## Called by

`admin_api`, `inventory`, `makerspaces`, `managed_hosting`, `operations`, `payments`, `procurement`,
`tenant_migration`.

## When its module is off

With `shop` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens disappear.
Stored rows stay and come back when the module is switched on again. A deployment can leave the app out completely by
naming `shop` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables, migrations and purge
plans stay.

## Tests

`backend/tests/shop/`.

Run them with `./scripts/dev.sh test --area shop`.
