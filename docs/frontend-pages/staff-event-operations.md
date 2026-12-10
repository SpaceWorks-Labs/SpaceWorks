# Events

## Route(s)

- `/admin/events`
- `/m/:slug/admin/events`

**Audience** Staff. `manage_events` and `events`. Drawers and programme controls apply event capabilities separately. See the [console path rules](README.md#staff-console).

## What the page does

Create and manage events, registrations and check-in. An event can also offer ticketing, forms, evaluations and publication tools. Filters show no results independently of request errors.

## What changed for 1.0.0 and why

- Readiness, event-day, forms and publishing tools were added so organizers can prepare and run an event in one workspace. `f49a248b6`
- Ticketing and application, attendance and crew operations were added as dedicated staff tasks. `4acbe6de9`, `d3ba51adc`

## Backend it talks to

GET and POST `/admin/makerspaces/:id/events/`. Event detail and registrations use event-scoped staff endpoints. Keys include `eventKeys.list`, `eventKeys.detail`, `eventKeys.registrations` and `collaborationKeys.forEvent`.

## Source

- [frontend/src/features/staff/EventsPanel.tsx](../../frontend/src/features/staff/EventsPanel.tsx)
- [frontend/src/features/staff/eventsApi.ts](../../frontend/src/features/staff/eventsApi.ts)
- [frontend/src/features/staff/eventsApiTypes.ts](../../frontend/src/features/staff/eventsApiTypes.ts)
