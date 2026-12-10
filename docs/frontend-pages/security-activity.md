# Account security activity

## Route(s)

- `/member/account/security-activity`
- `/m/:slug/member/account/security-activity`

**Audience** Signed-in person. `ProgrammeAccess` admits the person session and the endpoint returns that person’s activity.

## What the page does

Read recent account security activity. The page shows loading, a paginated list, empty state or a failed read.

## What changed for 1.0.0 and why

- Account extras were added alongside programme and form updates so account information can be reached independently. `f49a248b6`

## Backend it talks to

GET `/member/security-activity/?page=:page`. Key `['member-security-activity', sessionIdentity, page]`.

## Source

- [frontend/src/features/accountActivity/SecurityActivityPage.tsx](../../frontend/src/features/accountActivity/SecurityActivityPage.tsx)
- [frontend/src/features/events/programme/ProgrammeRoutes.tsx](../../frontend/src/features/events/programme/ProgrammeRoutes.tsx)
