# Spaces administration

## Route(s)

- `/admin/platform-spaces`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. Individual controls depend on runtime configuration and space state. See the [console path rules](README.md#staff-console).

## What the page does

Find a space, inspect health, create spaces and access permitted controls such as announcements or a space transition. Shows loading, no matches and failures. State changes report their result.

## What changed for 1.0.0 and why

- The Spaces tab and notices were added so operators can administer spaces and communicate paused status. `c83723fbb`
- Onboarding search uses the shared search field so controls read consistently. `a19f7e26d`

## Backend it talks to

GET `/admin/platform/space-health` and `/admin/platform/space-health/:id`. Space actions use `/admin/platform/spaces/:id/:action`. Announcements use `/admin/platform/announcements`.

## Source

- [frontend/src/features/staff/platformSpaces/PlatformSpacesPanel.tsx](../../frontend/src/features/staff/platformSpaces/PlatformSpacesPanel.tsx)
