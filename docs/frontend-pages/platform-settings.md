# Platform settings

## Route(s)

- `/admin/platform`
- `/admin/platform/:section`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. Deployment configuration governs sections within the panel. See the [console path rules](README.md#staff-console).

## What the page does

Review deployment-wide settings and service connections. The screen shows loading, failed settings reads, pending writes and validation errors in the relevant section.

## What changed for 1.0.0 and why

- Email transport validation and deployment warnings were added so platform operators can see invalid or incomplete configuration (FP2 A/E). `c0ba4c3f5`

## Backend it talks to

Platform settings and status clients, including GET `/admin/platform/dashboard` under `['platform-dashboard']`.

## Source

- [frontend/src/features/staff/PlatformSettingsPanel.tsx](../../frontend/src/features/staff/PlatformSettingsPanel.tsx)
