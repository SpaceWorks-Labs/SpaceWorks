# Discover events

## Route(s)

- `/discover`

**Audience** Anonymous. Search returns publicly discoverable events.

## What the page does

Filter events and organizers, page through results and open an event. The page shows a loader, a no-results state and errors for failed reads.

## What changed for 1.0.0 and why

- Published events became discoverable alongside the new event website. `5cb8c1992`
- Transient failures can be retried so visitors can recover the search when the service returns. `a927dfaf2`

## Backend it talks to

GET `/discover/events/` and `/discover/events/organizers/`. Keys are `['event-discover', filters, page]` and `['event-discover-organizers']`.

## Source

- [frontend/src/features/events/EventDiscoverPage.tsx](../../frontend/src/features/events/EventDiscoverPage.tsx)
