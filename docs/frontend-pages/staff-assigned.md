# Assigned resources

## Route(s)

- `/admin/assigned-events`
- `/guest-admin/assigned-events`

**Audience** Staff / grant holder. Uses event or booking grants from the session. A single-tenant deployment binds the page to the locked space. The tab disappears when both Events and Bookings are unavailable. See the [console path rules](README.md#staff-console).

## What the page does

Open the events or booking resources you were assigned. The workspace shows when an assignment or the relevant locked space cannot be used.

## What changed for 1.0.0 and why

- Event-scoped grants were added so assigned staff can reach their event without a space-wide role. `ed0baa6b4`
- Assigned resources uses one page heading so the combined workspace has a clear title. `d5afd0ddd`

## Backend it talks to

Granted event and booking APIs used by the granted panels. Access starts with the grant lists in the session payload.

## Source

- [frontend/src/features/staff/GrantedResourcesPanel.tsx](../../frontend/src/features/staff/GrantedResourcesPanel.tsx)
- [frontend/src/features/staff/GrantedEventsPanel.tsx](../../frontend/src/features/staff/GrantedEventsPanel.tsx)
- [frontend/src/features/staff/GrantedBookingSpacesPanel.tsx](../../frontend/src/features/staff/GrantedBookingSpacesPanel.tsx)
