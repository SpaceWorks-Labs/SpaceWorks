# Event check-in station

## Route(s)

- `/event-check-in/:stationToken`
- `/m/:slug/event-check-in/:stationToken`

**Audience** Event desk operator with station link. The page uses the station token and station session. The backend limits data and actions to the station’s event.

## What the page does

Start a station session, look up attendee credentials and check in arrivals. The offline roster and sync support the desk when the network is unavailable. Shows pending, rejected and failed operations.

## What changed for 1.0.0 and why

- The check-in UI was completed for event-day station use and explicit failure feedback (FP-C). `ec0fd7340`

## Backend it talks to

Session, roster, badge and sync endpoints under `/event-checkin-stations/:token/`. Station requests use their own client.

## Source

- [frontend/src/features/events/EventCheckInStationPage.tsx](../../frontend/src/features/events/EventCheckInStationPage.tsx)
