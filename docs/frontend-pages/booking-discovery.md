# Discover bookings

## Route(s)

- `/discover/bookings`

**Audience** Anonymous. Public search returns resources eligible for discovery.

## What the page does

Filter and page through public bookable resources, then open the resource’s site. The results distinguish loading, no matches and a failed search.

## What changed for 1.0.0 and why

- The screen offers retry where the request can recover so visitors can rerun a failed read. `a927dfaf2`

## Backend it talks to

GET `/discover/bookings/`. Key `['booking-discover', filters, page]`.

## Source

- [frontend/src/features/bookings/BookingDiscoverPage.tsx](../../frontend/src/features/bookings/BookingDiscoverPage.tsx)
