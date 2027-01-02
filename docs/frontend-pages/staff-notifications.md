# Staff inbox and personal channels

## Route(s)

- `/admin/notifications`
- `/m/:slug/admin/notifications`
- `/guest-admin/notifications`
- `/admin/channels`
- `/m/:slug/admin/channels`
- `/guest-admin/channels`

**Audience** Staff / superadmin where admitted. Inbox allows superadmin or effective actions with `notifications`. My notification channels requires a person with effective actions. Individual channel connections are checked separately. See the [console path rules](README.md#staff-console).

## What the page does

Read, filter and mark personal notices. On My notification channels, manage personal destinations and preferences. The screens distinguish empty rows, loading, errors and refused actions.

## What changed for 1.0.0 and why

- Snooze, archive and restore were added so account holders can organize personal notices. `473643326`
- The inbox can mark notices read by feature so staff can clear one group of work. `78f0dc63a`
- Event labels use neutral translated wording so shared notification keys read sensibly across areas. `374a4d614`

## Backend it talks to

GET `/notifications/inbox/:makerspaceId` and `/notifications/inbox/:makerspaceId/unread-count`, plus personal channel endpoints through the notification contract client. Inbox keys include `['notifications-inbox', makerspaceId, mode, recipient, …]`. Channel keys use `channelKeys.channels`, `endpoints` and `preferences`.

## Source

- [frontend/src/features/staff/panels/NotificationInbox.tsx](../../frontend/src/features/staff/panels/NotificationInbox.tsx)
- [frontend/src/features/notifications/MyNotificationSettings.tsx](../../frontend/src/features/notifications/MyNotificationSettings.tsx)
