# inventory

## Owns

The catalogue: products, categories, individually tracked assets, equipment kits and consumable plans, the public
catalogue, and all quantity arithmetic. Availability never goes below zero.

Entry points for other apps: `availability.reserve_for_request`, `availability.issue_items`,
`availability.return_items`, `availability.outstanding_units`.

## Main models

`InventoryProduct`, `EquipmentConsumablePlan`, `Category`, `InventoryAsset`, `EquipmentKitVersion`,
`EquipmentKitAllocation`, `EquipmentKitTemplate`, `EquipmentConsumableUseReceipt`, `EquipmentProposalReceipt`,
`InventoryStockSnapshot`, `InventoryWatch`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/equipment-kits` | 5 | decided in the view, by space, record or role: see [equipment_kit_views.py](equipment_kit_views.py) |
| `/api/public/{makerspace_slug}/inventory` | 4 | decided in the view, by space, record or role: see [views.py](views.py), [views_watch.py](views_watch.py) |
| `/api/v1/public/{makerspace_slug}/inventory` | 4 | decided in the view, by space, record or role: see [views.py](views.py), [views_watch.py](views_watch.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/consumables` | 3 | decided in the view, by space, record or role: see [views_consumable_sources.py](views_consumable_sources.py), [views_consumables.py](views_consumables.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/inventory` | 2 | decided in the view, by space, record or role: see [reorder_views.py](reorder_views.py) |
| `/api/v1/public/{makerspace_slug}/equipment-kits` | 2 | decided in the view, by space, record or role: see [equipment_public_kit_views.py](equipment_public_kit_views.py) |
| `/api/public/makerspaces` | 1 | public |
| `/api/public/{makerspace_slug}/stats` | 1 | public |
| `/api/v1/public/makerspaces` | 1 | public |
| `/api/v1/public/{makerspace_slug}/stats` | 1 | public |
| `/control/inventory/inventoryproduct/bulk-import` | 1 | superadmin, in the Django admin |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `snapshot_stock_task` | daily at 00:15 UTC |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `post_save` of `Makerspace`.

## Settings, module and capability keys

- Module keys: `public_inventory` (core), `asset_units`.
- Switches under those modules: `inventory.notify_when_back`, `inventory.expected_back`.
- Settings read: `APICLIENT_REQUIRE_NONCE`, `API_CLIENT_AUTH_REQUIRED`, `CORS_ALLOWED_ORIGINS`,
`DEMO_SEED_FRESH_ONLY`, `HMAC_CLIENT_ID`, `HMAC_MAX_CLOCK_SKEW_SECONDS`, `HMAC_PROTECTED_PATH_PREFIXES`,
`HMAC_SECRET`, `LANGUAGE_CODE`, `PUBLIC_IMAGE_ALLOWED_MIME`, `PUBLIC_IMAGE_BASE_URL`, `PUBLIC_IMAGE_BUCKET`,
`PUBLIC_IMAGE_MAX_BYTES`, `PUBLIC_IMAGE_URL_TTL_SECONDS`, `PUBLIC_INVENTORY_SORT_VISIBLE_ONLY`,
`STORAGE_CAPABILITIES_FILE` and 1 more; also the shared `AWS_` storage settings. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_CONVERSION_UNITS` (500), `MAX_QUERY_LENGTH` (200), `MAX_STOCK_QUANTITY` (1,000,000),
`MAX_STORED_STOCK_QUANTITY` (2,147,483,647), `MAX_VERSION` (2,147,483,647), `LIMITED_STOCK_DIVISOR` (5),
`NONCE_MAX_LENGTH` (128), `TTL_SECONDS` (60), `UPCOMING_LIMIT` (6).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `boxes`, `core`, `encryption`, `events`, `evidence`,
`groupings`, `hardware_requests`, `integrations`, `machines`, `maker_formats`, `makerspaces`, `operations`,
`payments`, `presence`, `procurement`, `separability`, `shop`, `storage_capabilities`, `tenant_migration`.

## Called by

`accounts`, `admin_api`, `backup`, `bookings`, `boxes`, `card_designs`, `devices`, `events`, `hardware_requests`,
`id_programmes`, `machines`, `maintenance`, `makerspaces`, `operations`, `organizations`, `payments`, `presence`,
`procurement`, `shop`, `tenant_migration`, `warranty`.

## When its module is off

With `asset_units` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out of a
deployment (core inventory: items and availability math).

## Tests

`backend/tests/inventory/`.

Run them with `./scripts/dev.sh test --area inventory`.
