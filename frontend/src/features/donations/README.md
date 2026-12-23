# donations

Donation pages, campaigns, pledges and gift status for a person or a guest.

## Screens

`DonatePage`, `GuestGiftPage`, `GuestPledgePage`, `AmountPicker`, `DonationRoutes`, `DonationShell`, `GiftStatusView`,
`GuestClaimNotice`, `GuestPaidClaim`, `MemberGifts`, `NonprofitNote`, `PledgeCard`.

## Routes

- `/donate`: `DonatePage`
- `/donate/campaign/:campaign`: `DonatePage`
- `/donate/gift/:token`: `GuestGiftPage`
- `/donate/pledge/:token`: `GuestPledgePage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `donationsApi.ts`.
- Shared helpers: `tenantPublicRequest`, `getAccessToken`, `memberRequest`, `memberRequestBlob`.
- `queryKey` roots: `public-event-sponsors`.

## Who can see it

Public while the space takes donations (`finance.donations`). A guest link opens only that gift or pledge.
