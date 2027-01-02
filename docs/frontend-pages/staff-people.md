# Staff and roles

## Route(s)

- `/admin/users`
- `/m/:slug/admin/users`

**Audience** Space manager / superadmin. `manage_makerspace` or superadmin. Staff role operations have separate authority and recent reauthentication checks. See the [console path rules](README.md#staff-console).

## What the page does

Review staff assignments, send invitations and inspect the role catalogue. Eligible staff can grant or revoke roles within their scope. Empty lists, pending invitation actions and failed or refused changes get distinct feedback.

## What changed for 1.0.0 and why

- Staff accounts were replaced with role grants and invitations on the person’s account, so an existing sign-in can hold staff authority. `baa6975d7`, `f1b853f5c`

## Backend it talks to

`/admin/makerspaces/:id/staff-roles/` and the staff invitation and role catalogue clients. Keys `staffRolesKey`, `invitationsKey` and `spaceRolesKey`.

## Source

- [frontend/src/features/staff/panels/Users.tsx](../../frontend/src/features/staff/panels/Users.tsx)
