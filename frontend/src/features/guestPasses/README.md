# guestPasses

Guest and day passes: a member bringing a guest, buying a day pass, and the desk that issues and scans them.

## Screens

`GuestPassDesk`, `BringAGuest`, `DayPassProductsSettings`, `DayPassShop`, `GuestPassIssueDialog`,
`GuestInvitations`, `GuestPassPolicySettings`, `GuestPassScan`, `MyGuestPasses`, `OpenInvites`, `PublicDayPasses`,
`StaffInvitations`, `WalkInGuestPassResult`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `staffRequest`, `tenantPublicRequest`.
- `queryKey` roots: `payments`, `member`, `presence`.
- Invalidates: `payments`, `member`, `presence`.

## Who can see it

Members, staff at the desk, and the public day-pass list when the space offers it.
