# Email templates and delivery log

## Route(s)

- `/admin/email-templates`
- `/m/:slug/admin/email-templates`
- `/admin/email-log`
- `/m/:slug/admin/email-log`

**Audience** Staff. Email templates admits `edit_inventory`, `manage_printing`, `manage_machines`, `manage_devices`, `manage_events` or `manage_bookings`. Delivery log requires `manage_makerspace`. Streams are filtered by the server. See the [console path rules](README.md#staff-console).

## What the page does

Select a template, preview it and save available edits. The delivery log shows delivery status and destinations, including skipped messages. Screens show no rows, loading, preview or edit errors and refused actions.

## What changed for 1.0.0 and why

- Staff sub-screens gained contextual Help links so people can open instructions from the panel. `657a30cd1`

## Backend it talks to

`/admin/makerspace/:id/email-templates` and `/preview`, plus notification deliveries and `/admin/makerspace/:id/notification-destinations`. Keys include `['email-templates', id]` and `['notification-deliveries', id, filters]`.

## Source

- [frontend/src/features/staff/panels/EmailTemplatesPanel.tsx](../../frontend/src/features/staff/panels/EmailTemplatesPanel.tsx)
- [frontend/src/features/staff/panels/DeliveryLogPanel.tsx](../../frontend/src/features/staff/panels/DeliveryLogPanel.tsx)
