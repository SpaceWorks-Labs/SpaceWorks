# hardware_requests

## Owns

The loan workflow from request to return: review, box assignment, issue, partial and full return, lost items,
renewals, reservations, waitlists, direct handouts, public self-checkout and kiosk replay. It is the only place a
request changes state.

Entry points for other apps: `workflow.submit_request`, `workflow.accept_request`, `workflow.issue_request`,
`workflow.return_items`.

## Main models

`HardwareRequest`, `PublicToolLoan`, `HardwareRequestItem`, `ReplayCommand`, `RequesterAccountability`, `ReturnEvent`,
`HardwareRequestItemAsset`, `LoanReservationPolicy`, `LoanWaitlistEntry`, `PublicProblemReport`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/kiosk-stations` | 5 | signed-in person; public |
| `/api/v1/public/{makerspace_slug}/tools` | 4 | signed-in person; account-less only where the space has no member accounts |
| `/api/v1/public/{makerspace_slug}/requests` | 3 | public; signed-in person; account-less only where the space has no member accounts |
| `/api/v1/admin/makerspace/{makerspace_id}/requests` | 2 | staff with `ACCEPT_REQUEST`, `RETURN_REQUEST` |
| `/api/v1/member/makerspaces/{makerspace_id}/waitlist` | 2 | signed-in person |
| `/api/v1/admin/direct-loans/{pk}/return` | 1 | staff with `RETURN_REQUEST` |
| `/api/v1/admin/inventory/{pk}/chain-of-custody` | 1 | staff with `VIEW_AUDIT` |
| `/api/v1/admin/kiosk-replays/{pk}` | 1 | staff action, per route: see the view |
| `/api/v1/admin/kiosk-replays/{pk}/resolve` | 1 | staff action, per route: see the view |
| `/api/v1/admin/makerspace/{makerspace_id}/accepted-requests` | 1 | staff with `ISSUE_REQUEST` |
| `/api/v1/admin/makerspace/{makerspace_id}/active-loans` | 1 | staff with `ISSUE_REQUEST`, `RETURN_REQUEST` |
| `/api/v1/admin/makerspace/{makerspace_id}/direct-loan-members` | 1 | staff with `ISSUE_DIRECT_LOAN`, `MANAGE_MEMBERS` |

25 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. The actions are the ones the view itself names; a service may check more. "Public" means no sign-in; such
a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `cleanup_replay_commands_task` | daily at 03:20 UTC |
| `send_return_reminders_task` | hourly at minute 0 |
| `sweep_loan_pickups_task` | every 15 minutes |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `post_save` of `RequesterAccountability`.

## Settings, module and capability keys

- Module keys: `request_workflow` (core), `guest_handover`.
- Switches under those modules: `loans.renewals`, `loans.limits`, `charges.loans`, `loans.fee_waivers`,
`loans.reservations`, `loans.pickup_windows`, `loans.waitlist`, `loans.withdrawals`.
- Settings read: `CRON_SECRET`, `EVIDENCE_ALLOWED_MIME`, `EVIDENCE_MAX_BYTES`, `EVIDENCE_URL_TTL_SECONDS`,
`KIOSK_COMMAND_MAX_AGE_SECONDS`, `KIOSK_REPLAY_CLAIM_TIMEOUT_SECONDS`, `KIOSK_REPLAY_CLEANUP_BATCH_SIZE`,
`KIOSK_REPLAY_RETENTION_SECONDS`, `PII_ENCRYPTION_DUAL_READ`, `PII_ENCRYPTION_ENABLED`,
`PUBLIC_KIT_PREVIEW_REQUIRE_ELIGIBLE_TARGET`; also the shared `AWS_` storage settings. Meanings are in the
[environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `DEFAULT_LIMIT` (200), `MAX_LIMIT` (500), `MAX_REMARK` (1,000), `EVIDENCE_GRANT_MAX_AGE` (3,600).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `boxes`, `core`, `encryption`, `events`, `evidence`,
`groupings`, `integrations`, `inventory`, `machines`, `maintenance`, `maker_formats`, `makerspaces`,
`managed_hosting`, `notifications`, `openapi_contract`, `operations`, `payments`, `presence`, `separability`,
`space_controls`, `storage_capabilities`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `boxes`, `card_designs`, `data_export`, `devices`,
`events`, `evidence`, `hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`,
`makerspaces`, `managed_hosting`, `member_answers`, `openapi_contract`, `operations`, `organizations`, `payments`,
`payments_rail`, `presence`, `procurement`, `shop`, `space_controls`, `tenant_migration`, `warranty`.

## When its module is off

With `guest_handover` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out of a
deployment (the request workflow state machine).

## Tests

`backend/tests/hardware_requests/`.

Run them with `./scripts/dev.sh test --area lending`.
