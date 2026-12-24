# event_reimbursements

## Owns

Travel and cost support for event participants: programmes and budgets, requests, awards, expense claims, decisions
and appeals. The payout itself is recorded by `payments`.

Entry points for other apps: the claim and award services.

## Main models

`ReimbursementClaim`, `GrantAward`, `ClaimDecision`, `ClaimRevision`, `ReimbursementBudgetPool`,
`ReimbursementProgramme`, `BudgetReservation`, `ClaimLine`, `GrantRequest`, `BudgetEntry`, `ClaimAppeal`,
`ClaimAttendanceAttestation`. The app has 16 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/events/{pk}/reimbursements` | 14 | staff action, per route: see the view |
| `/api/v1/member/makerspaces/{makerspace_id}/events` | 11 | signed-in person |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. The actions are the ones the
view itself names; a service may check more. "Public" means no sign-in; such a route may still need a signed link, a
code or a key. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `sweep_deadlines_task` | every 5 minutes |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `event_reimbursements`.
- Settings read: none.

## Constants

Its limits: `MAX_DEADLINE_ATTEMPTS` (6), `ESTIMATE_MAX_MINOR` (10,000,000).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `encryption`, `events`, `forms_schema`, `integrations`, `makerspaces`,
`managed_hosting`, `operations`, `organizations`, `payments`, `presence`, `separability`, `tenant_migration`.

## Called by

`events`, `makerspaces`, `managed_hosting`, `operations`, `payments`, `tenant_migration`.

## When its module is off

With `event_reimbursements` off for a space, the matching routes answer 404 with the code `module_disabled` and the
screens disappear. Stored rows stay and come back when the module is switched on again. A deployment can leave the app
out completely by naming `event_reimbursements` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while
tables, migrations and purge plans stay.

## Tests

`backend/tests/event_reimbursements/`.

Run them with `./scripts/dev.sh test --area event_reimbursements`.
