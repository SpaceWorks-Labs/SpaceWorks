# Platform people and roles

## Route(s)

- `/admin/platform-access`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. Sensitive actions retain their platform authority and confirmation checks. See the [console path rules](README.md#staff-console).

## What the page does

Review platform people and space staff roles. The page brings together eligible lookup, assignment and account actions. Searches and panels show loading, no results and row-level failure feedback.

## What changed for 1.0.0 and why

- Staff and roles now supports grants and invitations on people’s accounts so operators manage authority independently of account creation. `baa6975d7`

## Backend it talks to

Platform people operations and the space staff-role APIs. Account restrictions can call `/admin/users/:id/restrict`.

## Source

- [frontend/src/features/staff/platformConsole/PlatformAccessPage.tsx](../../frontend/src/features/staff/platformConsole/PlatformAccessPage.tsx)
- [frontend/src/features/staff/panels/Users.tsx](../../frontend/src/features/staff/panels/Users.tsx)
