# Audit log

## Route(s)

- `/admin/audit`
- `/m/:slug/admin/audit`

**Audience** Staff. `canReadAudit(actions)` in `auditAreas.ts` admits the full or area-scoped reader. See the [console path rules](README.md#staff-console).

## What the page does

Filter audit history and open entries. Verification separates a pending run from a completed result or a failed check. Lists show loading and no results independently.

## What changed for 1.0.0 and why

- Audit verification shows real run states so verification in progress or unavailable is distinguishable from a result. `25eb91d06`

## Backend it talks to

Audit log client and `/admin/makerspace/:id/audit-verifications`. Key `['audit-verification', id, runId]`. The shared panel can read `/admin/audit-logs` in platform mode.

## Source

- [frontend/src/features/staff/panels/AuditLog.tsx](../../frontend/src/features/staff/panels/AuditLog.tsx)
- [frontend/src/features/staff/panels/auditAreas.ts](../../frontend/src/features/staff/panels/auditAreas.ts)
