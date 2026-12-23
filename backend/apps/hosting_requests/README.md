# hosting_requests

## Owns

Applications to host a new space on a managed platform, their review and invitations. It does nothing on a self-hosted
install.

Entry points for other apps: `availability.require_applications_open`.

## Main models

`HostingRequest`, `HostingRequestRevision`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/public/hosting` | 6 | no staff action named in the view |
| `/api/v1/admin/makerspaces/{makerspace_id}/hosting-invitations` | 2 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/organizations/{pk}/hosting-invitations` | 2 | `MANAGE_MAKERSPACE` |
| `/api/v1/admin/platform/hosting-requests` | 1 | no staff action named in the view |
| `/control/hosting_requests/hostingrequest/{pk}/create-makerspace` | 1 | no staff action named in the view |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A route without a staff action
is public, belongs to the signed-in person, is superadmin-only, or checks its authority deeper in a service: read the
view.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `sweep_hosting_requests_task` | daily at 03:45 UTC |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `HOSTING_APPLICATIONS_OPEN`, `HOSTING_REQUEST_RESUBMIT_ENABLED`, `PUBLIC_APP_BASE_URL`,
`PUBLIC_SPACE_REQUESTS_ENABLED`. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_LOOPS` (10), `MAX_OPEN_PER_PERSON` (3), `BATCH` (500).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `hardware_requests`, `integrations`, `makerspaces`, `managed_hosting`,
`organizations`, `space_controls`, `tenant_migration`.

## Called by

`makerspaces`, `managed_hosting`, `space_controls`.

## When its module is off

The app cannot be left out of a deployment (the onboarding request queue, which does nothing on a self-hosted install).

## Tests

`backend/tests/hosting_requests/`.

Run them with `./scripts/dev.sh test --area platform`.
