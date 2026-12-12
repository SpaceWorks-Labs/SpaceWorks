# Bookings

## Route(s)

- `/admin/bookings`
- `/m/:slug/admin/bookings`

**Audience** Staff. `manage_bookings` and `bookings`. Recurring bookings use `bookings.recurring`. See the [console path rules](README.md#staff-console).

## What the page does

Manage bookable resources, inspect the schedule, act on booking requests and record check-in. List filters, pending operations and validation errors have their own feedback.

## What changed for 1.0.0 and why

- Staff can check in a booking from its confirmation QR so arrivals can be recorded at the desk. `bc117f87f`
- The booking calendar switches to an agenda on phones and keeps form controls in view so the workspace fits narrow screens. `e9630c295`

## Backend it talks to

GET and POST `/admin/makerspaces/:id/spaces/`. Read resource bookings at `/admin/spaces/:id/bookings/` and quote using `/admin/spaces/:id/bookings/quote/`. Decisions use `/admin/bookings/:id/:action/`. Keys `bookingKeys.spaces`, `bookingKeys.detail` and `bookingKeys.bookings`.

## Source

- [frontend/src/features/staff/BookingsPanel.tsx](../../frontend/src/features/staff/BookingsPanel.tsx)
- [frontend/src/features/staff/bookingsApi.ts](../../frontend/src/features/staff/bookingsApi.ts)
