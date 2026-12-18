# My bookings

## Route(s)

- `/member/bookings`
- `/m/:slug/member/bookings`

**Audience** Signed-in account. The Bookings tab requires `bookings`. The booking reads and actions use the owner session.

## What the page does

Review your bookings and open confirmation or available actions. The list has empty, loading and failure feedback.

## What changed for 1.0.0 and why

- Member history workflows were completed so people can return to their previous activity. `6773f90cf`
- Booking confirmations gained an arrival QR and a printable pass to support on-site check-in. `bc117f87f`, `026eb8ee1`

## Backend it talks to

GET `/public/:slug/my-bookings/` using the person session. Confirmation, check-out and rescheduling use the selected booking’s token. Key `['member', slug, 'bookings', recipient, period, page]`.

## Source

- [frontend/src/features/members/MemberArea.tsx](../../frontend/src/features/members/MemberArea.tsx)
- [frontend/src/features/members/MemberPortalTabs.tsx](../../frontend/src/features/members/MemberPortalTabs.tsx)
- [frontend/src/features/bookings/MyBookings.tsx](../../frontend/src/features/bookings/MyBookings.tsx)
- [frontend/src/features/bookings/bookingConfirmationApi.ts](../../frontend/src/features/bookings/bookingConfirmationApi.ts)
