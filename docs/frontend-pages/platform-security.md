# Platform security and audit

## Route(s)

- `/admin/platform-security`

**Audience** Platform superadmin. Multi-space console. Opens without selecting a space. Per-space security links still open the selected space. See the [console path rules](README.md#staff-console).

## What the page does

Read the platform audit log and open site-wide or per-space security controls. Loading, failed reads and audit verification outcomes are shown separately.

## What changed for 1.0.0 and why

- Audit verification shows its progress and failures so an operator can distinguish an unfinished check from a result. `25eb91d06`

## Backend it talks to

GET `/admin/audit-logs` in platform context plus platform security settings clients. The audit query is `['platform-audit', filters]`.

## Source

- [frontend/src/features/staff/platformConsole/PlatformSecurityPage.tsx](../../frontend/src/features/staff/platformConsole/PlatformSecurityPage.tsx)
- [frontend/src/features/staff/panels/AuditLog.tsx](../../frontend/src/features/staff/panels/AuditLog.tsx)
