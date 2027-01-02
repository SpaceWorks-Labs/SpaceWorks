# members

The member area: joining, plans and renewals, membership card and ID wallet, activity, loans, account, exports,
deletion and personal API access.

## Screens

Main components: `InviteAcceptPage`, `MemberAccountPage`, `MemberBorrowingHistoryPage`, `MemberShopOrdersPage`,
`OAuthConsentPage`, `PersonalApiAccessPage`, `WalletPage`, `ArchivedPayments`, `MemberArea`, `MemberAuthPanel`,
`MemberCardPanel`, `MemberProfilePanel`, `MemberRenewalPanel`, `MemberUsagePanel`. 72 smaller components sit beside
them.

## Routes

- `/account/api-access`: `PersonalApiAccessPage`
- `/member`: `MemberArea`
- `/member/account`: `MemberAccountPage`
- `/member/archived`: `ArchivedPayments`
- `/member/cards`: `WalletPage`
- `/member/cards/accept`: `InviteAcceptPage`
- `/member/loans/history`: `MemberBorrowingHistoryPage`
- `/member/shop-orders`: `MemberShopOrdersPage`
- `/member/shop-orders/:orderId`: `MemberShopOrdersPage`
- `/oauth/authorize`: `OAuthConsentPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `accountDeletionApi.ts`, `accountLink/accountLinkApi.ts`, `apiAccess/personalApiAccessApi.ts`,
`borrowingHistoryApi.ts`, `calendarFeeds/calendarFeedsApi.ts`, `certificates/certificateApi.ts`, `joinPlansApi.ts`,
`joinUnitsApi.ts`, `memberAccountApi.ts`, `memberCard/api.ts`, `memberDetailsApi.ts`, `memberRenewalApi.ts` and 3
more.
- Shared helpers: `memberRequest`, `staffRequest`, `memberRequestBlob`, `getAccessToken`, `tenantPublicRequest`,
`refreshAccessToken`.
- `queryKey` roots: `member`, `person`, `public`, `account-merge`, `event-ticket`, `member-shop-orders`,
`notify-contract`, `oauth-consent`, `payment-documents`, `public-config`, `public-event`, `public-events`.
- Invalidates: `member`, `event-ticket`, `member-shop-orders`, `notify-contract`, `payment-documents`, `person`,
`public-event`, `public-events`.

## Who can see it

The signed-in person. Tabs follow the `membership` and `member_accounts` modules.
