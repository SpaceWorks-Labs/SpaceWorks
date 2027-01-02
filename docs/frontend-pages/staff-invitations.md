# Staff, event and booking invitations

## Route(s)

- `/staff-invitations/accept`
- `/staff/event-invite`
- `/staff/booking-invite`

**Audience** Invited person. The person signs in and redeems the server-checked invitation. Event and booking invitations grant resource-scoped work.

## What the page does

Accept a staff invitation or a specific event or booking assignment. The screens handle missing invitations, sign-in, pending redemption and failed or successful acceptance.

## What changed for 1.0.0 and why

- A signed-in person now accepts a staff role so the grant attaches to the account they already use. `f1b853f5c`
- Resource grants let event staff receive a limited assignment without a general space role. `ed0baa6b4`

## Backend it talks to

POST `/auth/staff-invitations/accept`, `/admin/event-staff-invites/redeem/` and `/admin/booking-staff-invites/redeem/`.

## Source

- [frontend/src/features/auth/StaffInvitationAcceptPage.tsx](../../frontend/src/features/auth/StaffInvitationAcceptPage.tsx)
- [frontend/src/features/staff/EventStaffInvitePage.tsx](../../frontend/src/features/staff/EventStaffInvitePage.tsx)
- [frontend/src/features/staff/BookingStaffInvitePage.tsx](../../frontend/src/features/staff/BookingStaffInvitePage.tsx)
