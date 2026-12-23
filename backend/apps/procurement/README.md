# procurement

## Owns

The To-Buy list, vendors, purchase receipts and moving a bought item into stock.

Entry points for other apps: `services_bought.mark_bought`.

## Main models

`Vendor`, `ToBuyItem`, `ToBuyReceipt`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/procurement/makerspace/{makerspace_id}/to-buy` | 4 | `EDIT_INVENTORY`, `MANAGE_MACHINES`, `MANAGE_MAKERSPACE`, `MANAGE_PRINTING` |
| `/api/v1/procurement/makerspace/{makerspace_id}/vendors` | 2 | no staff action named in the view |
| `/api/v1/procurement/to-buy/receipts` | 2 | `EDIT_INVENTORY`, `MANAGE_PRINTING` |
| `/api/v1/procurement/to-buy/{pk}/receipts` | 2 | `EDIT_INVENTORY`, `MANAGE_PRINTING` |
| `/api/v1/procurement/to-buy/{pk}` | 1 | `EDIT_INVENTORY`, `MANAGE_MACHINES`, `MANAGE_MAKERSPACE`, `MANAGE_PRINTING` |
| `/api/v1/procurement/to-buy/{pk}/mark-bought` | 1 | `EDIT_INVENTORY`, `MANAGE_MACHINES`, `MANAGE_MAKERSPACE`, `MANAGE_PRINTING` |
| `/api/v1/procurement/to-buy/{pk}/move-to-inventory` | 1 | `EDIT_INVENTORY`, `MANAGE_MACHINES`, `MANAGE_MAKERSPACE`, `MANAGE_PRINTING` |
| `/api/v1/procurement/to-buy/{pk}/move-to-printing` | 1 | `EDIT_INVENTORY`, `MANAGE_MACHINES`, `MANAGE_MAKERSPACE`, `MANAGE_PRINTING` |
| `/api/v1/procurement/to-buy/{pk}/refill-consumable` | 1 | `EDIT_INVENTORY`, `MANAGE_MACHINES`, `MANAGE_MAKERSPACE`, `MANAGE_PRINTING` |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A route without a staff action
is public, belongs to the signed-in person, is superadmin-only, or checks its authority deeper in a service: read the
view.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives `pre_delete` of `ToBuyReceipt`, `post_delete` of `ToBuyReceipt`.

## Settings, module and capability keys

- Module keys: none of its own.
- Capability keys: `machines.tobuy`, `inventory.tobuy`.
- Settings read: `BOUND_DOCUMENT_UPLOAD_KEYS`, `EVIDENCE_URL_TTL_SECONDS`, `PROCUREMENT_RECEIPT_ALLOWED_MIME`,
`PROCUREMENT_RECEIPT_MAX_BYTES`, `STORAGE_CAPABILITIES_FILE`; also the shared `AWS_` storage settings. Meanings are in
the [environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `DEFAULT_LIST_LIMIT` (200), `MAX_LIST_LIMIT` (500).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `evidence`, `hardware_requests`, `inventory`, `machines`, `maker_formats`,
`makerspaces`, `operations`, `payments`, `separability`, `shop`, `tenant_migration`.

## Called by

`admin_api`, `inventory`, `machines`, `maintenance`, `makerspaces`, `operations`, `payments`, `shop`,
`tenant_migration`, `warranty`.

## When its module is off

A capability key that is off answers 404 with the code `feature_disabled` in the same way. A deployment can leave the
app out completely by naming `procurement` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while
tables, migrations and purge plans stay.

## Tests

`backend/tests/procurement/`.

Run them with `./scripts/dev.sh test --area inventory`.
