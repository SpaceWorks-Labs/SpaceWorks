# Warranties

## Route(s)

- `/admin/warranty`
- `/m/:slug/admin/warranty`

**Audience** Staff. `edit_inventory`, `manage_machines` or `manage_printing`. A matching warranty capability and a shipped warranty app are required. `loans.enabled` applies unless Machines is enabled. See the [console path rules](README.md#staff-console).

## What the page does

Find warranties for scoped items or machines and manage documents when authorized. Shows no warranties, loading and document or request errors.

## What changed for 1.0.0 and why

No user-visible changes since 0.9.3.

## Backend it talks to

Warranty reads by host and document operations under `/admin/warranty/:id/documents` and `/admin/warranty/documents/:id`. Key `['warranty', hostKind, hostId]`.

## Source

- [frontend/src/features/staff/panels/WarrantyPanel.tsx](../../frontend/src/features/staff/panels/WarrantyPanel.tsx)
