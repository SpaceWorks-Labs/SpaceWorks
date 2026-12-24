# payments_rail

## Owns

The optional online half of money: hosted checkout, the native payment sheet, provider connection, provider callbacks
and polling. It stores nothing; every result is written to the ledger in `payments`.

Entry points for other apps: its routes only.

## Main models

None.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/member/makerspaces/{makerspace_id}/payments/{payment_id}/checkout` | 1 | decided in the view, by space, record or role: see [views_member_checkout.py](views_member_checkout.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/payments/{payment_id}/mobile-intent` | 1 | signed-in person in the native app |
| `/api/v1/public/pay/{token}/checkout` | 1 | public |
| `/api/v1/admin/makerspace/{makerspace_id}/payments/{payment_id}/refund` | 1 | decided in the view, by space, record or role: see [views_refunds.py](../payments/views_refunds.py) |
| `/api/v1/payments/connect/callback` | 1 | decided in the view, by space, record or role: see [views_connect.py](views_connect.py) |
| `/api/v1/webhooks/stripe/connect` | 1 | the provider |
| `/api/v1/webhooks/stripe/{public_code}` | 1 | the provider |
| `/api/v1/webhooks/razorpay/{public_code}` | 1 | the provider |

The refund view and the two per-space webhook views live in `payments`; the rail mounts them (`config/urls.py` and
`urls.py`), so they go when the rail is left out. A webhook is accepted only with the provider's valid signature, and
the connect callback only with the one-time state a Space Manager's own request created.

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

Stored rows stay and come back when the module is switched on again. With `payments` off for a space:

- the two member checkout routes answer 404 with the code `module_disabled`;
- the pay-link checkout answers 503 with the code `payments_unavailable`;
- the three webhooks keep settling, because money already taken must never be stranded by a switch;
- the staff refund still works, so money taken earlier can be sent back;
- the connect callback still finishes an onboarding that a Space Manager started.

A deployment can leave the app out completely by naming `payments_rail` in `TOMBSTONED_APPS`: every route above goes,
with its admin pages and schema entries, while tables, migrations and purge plans stay.

## Tests

`backend/tests/payments_rail/`.

Run them with `./scripts/dev.sh test --area payments`.
