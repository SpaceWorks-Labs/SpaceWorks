# Superadmin console entry

## Route(s)

- `/superadmin`

**Audience** Platform superadmin. Central router only. Uses the separate platform session and its sign-in and recovery checks.

## What the page does

Restore or establish a platform session. The route can show pending authentication, a recovery state or the platform controls when admitted.

## What changed for 1.0.0 and why

- Superadmin sign-in gained second-factor and install-time sign-in configuration. `e7c2803a4`
- A completed sign-in remains in effect during background session restoration. `e6664421d`

## Backend it talks to

POST `/auth/login`, current account via `/auth/me` and GET `/recovery`. Keys `['staff', 'me']` and `['deployment-recovery-state']`.

## Source

- [frontend/src/features/staff/PlatformApps.tsx](../../frontend/src/features/staff/PlatformApps.tsx)
