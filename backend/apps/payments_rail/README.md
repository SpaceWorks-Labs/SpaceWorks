# payments_rail

## Owns

The optional online half of money: hosted checkout, the native payment sheet, provider connection, provider callbacks
and polling. It stores nothing; every result is written to the ledger in `payments`.

Entry points for other apps: its routes only.

## Main models

None.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/member/makerspaces/{makerspace_id}/payments` | 2 | no staff action named in the view |
| `/api/v1/payments/connect` | 1 | `MANAGE_MAKERSPACE` |
| `/api/v1/public/pay` | 1 | no staff action named in the view |
| `/api/v1/webhooks/stripe` | 1 | no staff action named in the view |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A route without a staff action
is public, belongs to the signed-in person, is superadmin-only, or checks its authority deeper in a service: read the
view.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `payments`.
- Switches under those modules: `payments.loans`, `payments.enabled`, `payments.donations`.
- Settings read: none.

## Constants

Its limits: `REFUND_PAGE_SIZE` (100).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `hardware_requests`, `makerspaces`, `payments`, `separability`,
`space_controls`, `tenant_migration`.

## Called by

`payments`.

## When its module is off

With `payments` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. A deployment can leave the app out
completely by naming `payments_rail` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables,
migrations and purge plans stay.

## Tests

`backend/tests/payments_rail/`.

Run them with `./scripts/dev.sh test --area payments`.
