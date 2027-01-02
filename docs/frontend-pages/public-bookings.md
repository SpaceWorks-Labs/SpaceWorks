# Book a resource and view its website

## Route(s)

- `/bookings`
- `/m/:slug/bookings`
- `/bookings/:resourceToken`
- `/m/:slug/bookings/:resourceToken`

**Audience** Anonymous / eligible booker. The space must expose Bookings. Booking and draft website preview have separate checks. Gate details are in `PublicBookingsPage.tsx` and `PublicBookingResourcePage.tsx`.

## What the page does

Choose a resource and time, complete the booking form and view the confirmation when eligible. The resource site can show photos, information and a route into booking. Unavailable slots, missing resources and submission errors have different states.

## What changed for 1.0.0 and why

- Resources gained public websites on the shared website infrastructure so a resource can have its own information page. `7874d1ddb`
- Confirmed bookings gained an arrival QR and printable passes so staff can check arrivals. `bc117f87f`, `026eb8ee1`

## Backend it talks to

GET `/public/:slug/spaces/`, `/public/:slug/spaces/:token/` and `/public/:slug/spaces/:token/availability/`. POST `/public/:slug/spaces/:token/book/`. Keys `publicBookingKeys.all`, `publicBookingKeys.availability` and `['public-booking-resource', slug, token]`.

## Source

- [frontend/src/features/bookings/PublicBookingsPage.tsx](../../frontend/src/features/bookings/PublicBookingsPage.tsx)
- [frontend/src/features/bookings/PublicBookingResourcePage.tsx](../../frontend/src/features/bookings/PublicBookingResourcePage.tsx)
- [frontend/src/features/bookings/publicBookingsApi.ts](../../frontend/src/features/bookings/publicBookingsApi.ts)
- [frontend/src/features/bookings/bookingWebsiteApi.ts](../../frontend/src/features/bookings/bookingWebsiteApi.ts)
