# space_controls

## Owns

Platform controls over a hosted space: pause, read-only, scheduled archive and purge, health, and platform
announcements.

Entry points for other apps: `write_policy.assert_space_writable`.

## Main models

`PlatformAnnouncement`, `PlatformAnnouncementEmailClaim`, `PlatformAnnouncementTarget`, `SpaceControlState`.

## API routes and permission actions

| Route group | Routes | Actions its views check |
| --- | --- | --- |
| `/api/v1/admin/platform/hosting-requests` | 4 | no staff action named in the view |
| `/api/v1/admin/platform` | 3 | no staff action named in the view |
| `/api/v1/admin/platform/announcements` | 3 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/read-only` | 2 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/schedule` | 2 | no staff action named in the view |
| `/api/v1/admin/platform/space-health/{makerspace_id}` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/archive` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/purge` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/suspend` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/transfer-ownership` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/unarchive` | 1 | no staff action named in the view |
| `/api/v1/admin/platform/spaces/{makerspace_id}/unsuspend` | 1 | no staff action named in the view |

2 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A route without a staff action is public, belongs to the signed-in person, is superadmin-only, or checks
its authority deeper in a service: read the view.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `run_space_schedules_task` | hourly at minute 23 |
| `send_announcement_emails_task` | every 5 minutes |

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `before_task_publish`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: none.

## Constants

Its limits: `DEFAULT_PURGE_GRACE_DAYS` (90), `BATCH` (50).

## Calls

`accounts`, `admin_api`, `audit`, `backup`, `core`, `hardware_requests`, `hosting_requests`, `integrations`,
`makerspaces`, `managed_hosting`, `operations`, `organizations`, `tenant_migration`.

## Called by

`admin_api`, `card_designs`, `core`, `data_export`, `events`, `evidence`, `hardware_requests`, `hosting_requests`,
`integrations`, `maintenance`, `makerspaces`, `managed_hosting`, `notifications`, `operations`, `payments`,
`payments_rail`, `tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (pause, read-only and schedules guard every write).

## Tests

`backend/tests/space_controls/`.

Run them with `./scripts/dev.sh test --area platform`.
