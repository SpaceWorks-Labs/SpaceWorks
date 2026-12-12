# Platform data and recovery

## Route(s)

- `/admin/platform-data`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. Capability and runtime facts govern the data tools it shows. See the [console path rules](README.md#staff-console).

## What the page does

Open deployment backup and restore tools, manage offsite copies and review restore drills where available. The page can also expose moving and importing a space when the deployment ships those tools. Progress and failures appear separately from an empty run history.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

Deployment backups and restore operations, plus `/admin/platform/restore-drills/settings`. Uses the backup, restore and restore-drill query clients.

## Source

- [frontend/src/features/staff/platformConsole/PlatformDataPage.tsx](../../frontend/src/features/staff/platformConsole/PlatformDataPage.tsx)
- [frontend/src/features/staff/BackupRestorePanel.tsx](../../frontend/src/features/staff/BackupRestorePanel.tsx)
