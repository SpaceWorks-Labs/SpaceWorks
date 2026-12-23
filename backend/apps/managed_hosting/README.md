# managed_hosting

## Owns

Plans, limits, usage thresholds and hosting invoices for a managed platform. Limits stay dormant until managed plans
are on.

Entry points for other apps: `availability.require_plans_enabled`.

## Main models

`HostingInvoice`, `HostingPlan`, `HostingInvoiceReceipt`, `PlatformHostingBillingSettings`, `PlatformLimitDefault`,
`PlatformThrottleRate`, `SpaceHostingType`, `SpaceLimitThreshold`, `SpacePlanAssignment`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/admin/platform` | 8 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/hosting-invoices` | 2 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/platform/hosting-invoices` | 2 | no staff action named in the view |
| `/api/v1/managed-hosting/webhooks` | 2 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/allowances` | 1 | no staff action named in the view |
| `/api/v1/admin/makerspace/{makerspace_id}/hosting-plan` | 1 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/makerspace/{makerspace_id}/limits` | 1 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/platform/hosting-plans` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/request-limits` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/hosting-type` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/limits` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/plan` | 1 | no staff action named in the view |

1 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A route without a staff action is public, belongs to the signed-in person, is superadmin-only, or checks
its authority deeper in a service: read the view.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `sweep_limit_thresholds_task` | cron `7,37 * * * *` |
| `sweep_managed_hosting_task` | hourly at minute 41 |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `MANAGED_BILLING_ONLINE_ENABLED`, `MANAGED_PLANS_ENABLED`, `PUBLIC_APP_BASE_URL`. Meanings are in the
[environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_DEFAULT` (9,223,372,036,854,775,807), `MAX_FACTOR` (10), `MAX_SPACES` (50), `MIN_FACTOR` (10),
`ABSOLUTE_MAX_PER_SECOND` (1,000), `PENDING_TTL` (120).

## Calls

`accounts`, `admin_api`, `analytics`, `audit`, `bookings`, `boxes`, `card_designs`, `core`, `devices`,
`event_reimbursements`, `events`, `evidence`, `hardware_requests`, `hosting_requests`, `integrations`, `machines`,
`makerspaces`, `notifications`, `operations`, `organizations`, `payments`, `presence`, `shop`, `space_controls`,
`tenant_migration`.

## Called by

`admin_api`, `analytics`, `apiclients`, `bookings`, `boxes`, `card_designs`, `devices`, `event_reimbursements`,
`events`, `evidence`, `hardware_requests`, `hosting_requests`, `integrations`, `machines`, `makerspaces`,
`notifications`, `operations`, `organizations`, `payments`, `presence`, `shop`, `space_controls`.

## When its module is off

The app cannot be left out of a deployment (the limiter is dormant unless MANAGED_PLANS_ENABLED on a managed
deployment).

## Tests

`backend/tests/managed_hosting/`.

Run them with `./scripts/dev.sh test --area platform`.
