# requestsHub

One queue of everything waiting for a staff decision.

## Screens

`RequestsHub`, `DecisionDialog`, `RequestsHubRow`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `requestsHubApi.ts`.
- Shared helpers: `staffRequest`.
- `queryKey` roots: `booking-queue`, `dashboard`, `event-registration-queue`, `refund-cases`.
- Invalidates: `booking-queue`, `dashboard`, `event-registration-queue`, `refund-cases`.

## Who can see it

Staff tab `decisions`, for anyone who holds an action that decides one of its types.
