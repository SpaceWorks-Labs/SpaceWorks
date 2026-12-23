# bookings

Public booking pages, the calendar and the form, booking websites, and a member's own bookings.

## Screens

`BookingDiscoverPage`, `PublicBookingResourcePage`, `PublicBookingsPage`, `AvailabilityCalendar`, `BookingCalendar`,
`BookingConfirmation`, `BookingReschedule`, `BookingResourceWebsite`, `DepartureForm`, `EventVenueBlock`,
`MyBookings`, `PublicBookingForm`, `SpaceDiscoveryCalendar`.

## Routes

- `/bookings`: `PublicBookingsPage`
- `/bookings/:resourceToken`: `PublicBookingResourcePage`
- `/discover/bookings`: `BookingDiscoverPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `bookingConfirmationApi.ts`, `bookingWebsiteApi.ts`, `publicBookingsApi.ts`.
- Shared helpers: `memberRequest`, `tenantPublicRequest`, `memberRequestBlob`, `publicV1Request`, `staffRequest`,
`tenantMemberRequest`.
- `queryKey` roots: `member`, `public-space-availability`, `booking-discover`, `booking-website`,
`public-booking-resource`, `public-event-venue`.
- Invalidates: `member`, `public-space-availability`.

## Who can see it

The public pages follow the `bookings` module; "my bookings" needs the person who booked. The staff side is in
`staff`.
