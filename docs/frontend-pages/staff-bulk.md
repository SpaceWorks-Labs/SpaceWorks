# Bulk import

## Route(s)

- `/admin/bulk-import`
- `/m/:slug/admin/bulk-import`

**Audience** Staff. `edit_inventory`, `loans.enabled` and `bulk_import`. See the [console path rules](README.md#staff-console).

## What the page does

Load inventory rows, preview validation and apply a valid import. Async imports show job progress. Empty rows, validation failures and failed jobs are visible.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

POST `/admin/makerspace/:id/inventory/import/preview`, `apply`, `jobs` and `sheet`. GET `/admin/makerspace/:id/inventory/import/jobs/:jobId`. Key `['bulk-import-job', makerspaceId, jobId]`.

## Source

- [frontend/src/features/staff/panels/BulkImport.tsx](../../frontend/src/features/staff/panels/BulkImport.tsx)
