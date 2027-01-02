# Limits and hosting

## Route(s)

- `/admin/platform-limits`
- `/admin/platform-limits/:id`
- `/admin/platform/spaces/:id/limits`

**Audience** Platform superadmin. Multi-space console. The older platform space limits link redirects into the limits page. Hosting controls use platform configuration. See the [console path rules](README.md#staff-console).

## What the page does

Search spaces and inspect or update eligible limits and hosting settings. Shows loading, no matches, validation, failure and the result of changes.

## What changed for 1.0.0 and why

- Managed quotas and storage accounting were applied to create flows so the limits shown to operators can be enforced (CX7). `e0081c667`
- Hosting and deployment feedback was completed so operators can see configuration issues (FP2 A/E). `c0ba4c3f5`

## Backend it talks to

`/admin/platform/space-health` and detail, plus platform request-limit, hosting-switch and per-space limits endpoints. Keys include `healthKey` and `limitsKey(id)`.

## Source

- [frontend/src/features/staff/platformSpaces/PlatformLimitsPage.tsx](../../frontend/src/features/staff/platformSpaces/PlatformLimitsPage.tsx)
