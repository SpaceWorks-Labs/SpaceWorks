# Backup and restore

## Route(s)

- `/admin/backup-restore`
- `/m/:slug/admin/backup-restore`

**Audience** Space manager / superadmin. `manage_makerspace` or superadmin. Deployment controls require a superadmin and an eligible runtime. See the [console path rules](README.md#staff-console).

## What the page does

View snapshots and available space restore controls. Deployment operators can see archive and restore progress. Lists distinguish an empty history, loading, processing and failed work.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

Backup status, space restore and archive APIs. Deployment includes `/admin/platform/backups` and `/admin/backups/:id/download-url`. Keys include `['backup-schedule']`, `['backup-settings']` and `['restore-operations']`.

## Source

- [frontend/src/features/staff/BackupRestorePanel.tsx](../../frontend/src/features/staff/BackupRestorePanel.tsx)
