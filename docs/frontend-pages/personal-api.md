# Personal API access and connected-app consent

## Route(s)

- `/account/api-access`
- `/oauth/authorize`

**Audience** Signed-in person / app authorization requester. Uses the person session. The OAuth route validates the incoming app request and only offers the permitted scopes.

## What the page does

List and revoke personal tokens and connected apps, or review an app’s requested access before approving or declining. The screens show loading, empty lists and invalid or failed consent.

## What changed for 1.0.0 and why

- Personal access and connected apps gained account-menu links so a person can find and manage the access they granted (#196). `e4002bed4`
- Token revocation gained a confirmation so it is harder to revoke one unintentionally. `b2da08ba1`

## Backend it talks to

`/auth/access-tokens`, `/auth/access-token-scopes`, `/auth/connected-apps` and `/auth/oauth/authorize`. Keys include `accessTokensKey`, `connectedAppsKey` and `['oauth-consent', query]`.

## Source

- [frontend/src/features/members/apiAccess/PersonalApiAccessPage.tsx](../../frontend/src/features/members/apiAccess/PersonalApiAccessPage.tsx)
- [frontend/src/features/members/apiAccess/OAuthConsentPage.tsx](../../frontend/src/features/members/apiAccess/OAuthConsentPage.tsx)
- [frontend/src/features/members/apiAccess/personalApiAccessApi.ts](../../frontend/src/features/members/apiAccess/personalApiAccessApi.ts)
