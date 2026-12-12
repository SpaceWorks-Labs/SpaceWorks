# Staff and handover console entry

## Route(s)

- `/admin/*`
- `/m/:slug/admin/*`
- `/guest-admin/*`

**Audience** Staff / assigned actor / superadmin. `StaffApp` restores a person or platform session, runs the applicable sign-in and second-factor checks and calls `getStaffAccess`. The guest route requires `guest_handover` when a space is selected.

## What the page does

Sign in, select a workspace when needed and land on an eligible page. A recognized but denied page can show Access denied with a link to an allowed workspace. The shell also handles panel loading and render errors.

## What changed for 1.0.0 and why

- Person sign-in gained passkey and CAPTCHA support as part of the security rollout (S-D). `f27160f6d`
- Session restore no longer undoes a completed sign-in, so the form stays dismissed while account details load. `e6664421d`

## Backend it talks to

Reads `/auth/me` and `/admin/makerspaces` in the staff workspace. Session admission uses the auth client.

## Source

- [frontend/src/features/staff/StaffApp.tsx](../../frontend/src/features/staff/StaffApp.tsx)
- [frontend/src/features/staff/StaffWorkspace.tsx](../../frontend/src/features/staff/StaffWorkspace.tsx)
- [frontend/src/features/staff/staffAccess.ts](../../frontend/src/features/staff/staffAccess.ts)
- [frontend/src/features/staff/staffTabs.ts](../../frontend/src/features/staff/staffTabs.ts)
