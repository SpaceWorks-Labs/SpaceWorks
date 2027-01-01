# notifications

## Owns

The staff and member inbox, member broadcasts, space notices, notification preferences, browser alerts and escalation
of unseen alerts. Mandatory messages do not depend on it: `integrations` sends those.

Entry points for other apps: `emit.emit_notification`.

## Main models

`NotificationInboxRow`, `SpaceNotice`, `BrowserAlertSubscription`, `BrowserFirebaseInstallation`,
`BrowserFirebaseRegistration`, `MemberBroadcast`, `MemberNotificationPreference`, `MemberPushDelivery`,
`Notification`, `NotificationEscalation`, `NotificationPreference`, `SpaceNoticeDismissal`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/notifications/inbox/{makerspace_id}/{pk}` | 4 | decided in the view, by space, record or role: see [views_inbox.py](views_inbox.py), [views_inbox_snooze.py](views_inbox_snooze.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/space-notices` | 3 | decided in the view, by space, record or role: see [views_notices.py](views_notices.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/space-notices` | 3 | signed-in person |
| `/api/v1/public/{makerspace_slug}/notices` | 2 | public |
| `/api/v1/notifications/announcements/{makerspace_id}` | 1 | decided in the view, by space, record or role: see [views_broadcasts.py](views_broadcasts.py) |
| `/api/v1/notifications/broadcasts/{makerspace_id}` | 1 | staff with `MANAGE_MEMBERS` |
| `/api/v1/notifications/broadcasts/{makerspace_id}/history` | 1 | staff with `MANAGE_MEMBERS` |
| `/api/v1/notifications/broadcasts/{makerspace_id}/recipient-preview` | 1 | staff with `MANAGE_MEMBERS` |
| `/api/v1/notifications/browser-alerts` | 1 | signed-in person |
| `/api/v1/notifications/browser-alerts/{makerspace_id}` | 1 | decided in the view, by space, record or role: see [views_browser_alerts.py](views_browser_alerts.py) |
| `/api/v1/notifications/browser-firebase` | 1 | decided in the view, by space, record or role: see [views_browser_firebase_global_resume.py](views_browser_firebase_global_resume.py) |
| `/api/v1/notifications/browser-firebase/{makerspace_id}/challenge` | 1 | decided in the view, by space, record or role: see [views_browser_firebase.py](views_browser_firebase.py) |

13 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `escalate_unseen_task` | every 5 minutes |
| `sweep_member_push` | every 5 minutes |

Started on demand by the app: `deliver_browser_alert`, `deliver_registration`, `deliver_member_push`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: `notifications`.
- Switches under those modules: `notifications.member_inbox`, `notifications.member_preferences`, `billing.reminders`,
`notifications.quiet_hours`, `notifications.digests`, `notifications.escalation`, `notifications.web_push`,
`notifications.inbox_snooze`, `notifications.notice_board`.
- Settings read: `CELERY_TASK_ALWAYS_EAGER`, `WEB_PUSH_BROWSER_SUBSCRIPTION_LIMITS_ENABLED`,
`WEB_PUSH_VAPID_PRIVATE_KEY`, `WEB_PUSH_VAPID_SUBJECT`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_FAILURES` (5), `ACTIVE_BROWSER_SUBSCRIPTION_LIMIT` (20), `BROADCAST_LIMIT` (2,000), `CLAIM_SECONDS`
(120), `FAILED_DELIVERY_DAYS` (365), `LEGACY_MEMBER_PUSH_MAX_ATTEMPTS` (5), `READ_INBOX_DAYS` (90), `RECORD_SIZE`
(4,096), `SENT_DELIVERY_DAYS` (90), `TTL` (300).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `core`, `encryption`, `integrations`, `machines`, `makerspaces`,
`managed_hosting`, `operations`, `payments`, `separability`, `space_controls`, `tenant_migration`, `tenant_rls`.

## Called by

`backup`, `encryption`, `events`, `hardware_requests`, `integrations`, `machines`, `makerspaces`, `managed_hosting`,
`operations`, `payments`, `tenant_migration`.

## When its module is off

With `notifications` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. A deployment can leave the app out
completely by naming `notifications` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables,
migrations and purge plans stay.

## Tests

`backend/tests/notifications/`.

Run them with `./scripts/dev.sh test --area notifications`.
