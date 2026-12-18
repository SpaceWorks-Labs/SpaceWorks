# Member inbox

## Route(s)

- `/member/inbox`
- `/m/:slug/member/inbox`

**Audience** Signed-in member. The tab requires `membership` and `notifications`. An active membership is required for activity. An OAuth callback carrying `state` is redirected to the account portal for verification.

## What the page does

Read personal notices and mark them read. Empty and failure states are separate from loading. OAuth link completion returns through the account portal. The Notices section requires `notifications.member_inbox`. Channels and preferences appear according to the settings for the space.

## What changed for 1.0.0 and why

- Mark-all-read can apply to one feature so members can clear a group of notices (FP2-F). `78f0dc63a`

## Backend it talks to

GET `/notifications/inbox/:makerspaceId` in the person session and the corresponding read-state actions. Preferences and channel connections use the notification contract client.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/members/MemberPortalTabs.tsx](../../frontend/src/features/members/MemberPortalTabs.tsx)
- [frontend/src/features/notifications/MemberNotifications.tsx](../../frontend/src/features/notifications/MemberNotifications.tsx)
- [frontend/src/features/notifications/PersonalInbox.tsx](../../frontend/src/features/notifications/PersonalInbox.tsx)
