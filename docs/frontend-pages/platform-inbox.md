# Inbox across spaces

## Route(s)

- `/admin/platform-inbox`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. The page links to each space’s inbox. See the [console path rules](README.md#staff-console).

## What the page does

See space-level inbox counts and open the corresponding space. Shows loading, no notices and failed queries.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

GET `/admin/platform/inbox`. Key `crossSpaceKeys.inbox`.

## Source

- [frontend/src/features/staff/platformConsole/PlatformInboxPage.tsx](../../frontend/src/features/staff/platformConsole/PlatformInboxPage.tsx)
