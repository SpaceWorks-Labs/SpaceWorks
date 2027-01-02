# Mobile API parity, Release 1.0.0

Audience: the Android and iOS app developers, and whoever continues this audit. Companion to
[the mobile PRD](MOBILE-APP-PRD.md) ("Release 1.0.0 additions", "Sign-in on mobile",
"Payments on mobile") and [the integration notes](../mobile-integration.md).

Scope (owner decisions 353 to 355): every API operation the web app calls must be callable by a native
device token with exactly the same checks as the web session (member, staff, space manager, platform),
with payments and sign-in covered end to end. This file is the working record: what was verified, what was
fixed, what is still open. The tables at the end are generated from the code and the OpenAPI snapshot, and a test
keeps them true (see "How the tables are kept true").

## How native tokens are admitted (verified in code)

- Every view uses the one default authenticator (`SpaceWorksJWTAuthentication`). No view relies on
  `request.session`. Only the browser's own sign-in, refresh and sign-out routes use a cookie or the page's origin; the
  tables mark them `web-only` and name the app's route. Views
  that set `authentication_classes = []` (username check, public discovery, signed device protocols) ignore
  the bearer entirely.
- Route gate (`accounts/surface_policy.enforce_request`): a native **member** grant reaches the member
  surface (`/member/`, `/public/`, `/auth/`, `/memberships/`, `/integrations/push/`, the personal
  `/notifications/inbox|preferences|announcements/`) and routes classed member-only. It never reaches a
  delegable route (organization or resource-grant authority is web-only).
- A native **staff** grant is fixed to one makerspace. Every staff route (`/admin/...`, classed
  membership-only or delegable) needs `X-Makerspace-Id` equal to that space, MFA verified at sign-in, and the
  route's own role and module checks. The server must also be able to *resolve the route's makerspace*
  (path `makerspace_id`, an object lookup, a body field or a token). A staff route whose space cannot be
  resolved answers 403 "Makerspace target could not be resolved". This is where native access was actually
  missing, and where the fixes below sit.
- Send `X-Makerspace-Id` only on space-scoped routes. On global routes (`/member/profile`, `/auth/...`,
  `/handles/check`) leave it out.
- Native sessions never carry organization-derived authority. Platform (superadmin) screens are **web-only by
  owner decision 356**: a superadmin never holds a phone token (`DeviceSuperadminNotSupported` and the platform
  browser-origin allow-list stay as they are), so the superadmin's optional MFA and any platform step-up are
  web-only too. Platform operations are therefore left out of the tables below.
- What was paid to a person, or is owed to one, and private answers are read in a browser session only: event payouts,
  the staff lists of prize claims and prize payouts, and the exports that hold them answer a phone with 403
  `full_session_required` (the rows say so): offer to open that page in the browser. Asking for an export and its status
  stay open to the app. A member's own prizes, claims and reimbursements do work on the phone
  (decision 2458).
- The same answer stands on the embedded dashboards, on a staff change of a registration answer that touches a private
  question, and on an audit check narrowed to one person or target (decision 2474). Ordinary answers stay editable on the
  phone. Audit entries about guarded money are listed and counted there too, but name nobody: show the text that stands
  in `actor_display`.

## Fixes made in this pass

| Fix | Files | Effect |
|---|---|---|
| Object-id staff routes made resolvable for a native header | `backend/apps/makerspaces/origin_scope_model_lookups.py` | consumable pool detail and adjustments, asset QR / fix-status / QR history, product QR history and asset list, membership extend / record / terms / consents / history / titles / waiver witness / verify, term cancel, plan detail and archive, title detail, invite-link revoke, invitation-request invite and decline, report schedules, asset warranty, asset generation now work for native staff (same RBAC; the header must match the object's space) |
| Scanned member-card check link resolves its space from the link token | `origin_scope_routes_catalog.py`, `origin_scope_routes.py` | `GET /admin/card-verifications/{token}/staff` works for a native staff scan; an unknown token still answers the view's uniform 404 |
| Lookup honours `product_pk` | `origin_scope_routes.py` | `GET /admin/inventory/{product_pk}/assets` resolves its product |
| Event programme staff routes resolve their event's space (MOB-STAFF) | `origin_scope_routes_mobstaff.py` (`PROGRAMME_MODEL_LOOKUPS`, merged into `MODEL_LOOKUPS`) | every `events-programme-admin-*` route (judging, tracks, teams, submissions, badges, certificates, broadcasts, forms, gallery, peoples-choice, mentor alerts, reaccept, sponsors ...) and the series guest list take the event's (or series') hosting makerspace from its `pk`. The same lookup now scopes the web custom origin, the tenant source gate and RLS; an unknown id or another space is refused 403 |
| API clients, OAuth apps, event image, organization bookings, bulk decisions, Telegram test, pickers (MOB-STAFF) | `origin_scope_routes_mobstaff.py` (merged by `origin_scope_routes_catalog.py`) | API client by id (nullable owner, native-only lookup in `origin_scope_native_staff.py`); OAuth app by application id (`TARGET_SET_LOOKUPS`); `POST /admin/events/{id}/image`, `/admin/spaces/{id}/organization-bookings/` by object; `POST /integrations/telegram/test-alert` from its body `makerspace_id`; `GET /admin/events/insights/` from `?makerspace=`; the space switcher, event host options and the three bulk-decision routes are space-neutral (RBAC already narrowed to the grant's one space, bulk rows authorised one by one) |
| Native member grant may redeem an event staff invite | `accounts/surface_policy.py` (`_NATIVE_MEMBER_MAY_USE`) | the route was classed delegable, so the native-member gate refused it despite decision 173; it now reaches the view, which checks the invite token (no header sent) |
| An account-only borrower selects the space for their own charges (MOB-AUTHPAY) | `makerspaces/origin_scope_own_charges.py`, `origin_scope.py`, `payments_rail/views_member_mobile.py` | `X-Makerspace-Id` is admitted without a membership only on the own-charge routes and only when `member_may_see_own_charges` admits the caller, so the web's borrower checkout now also works from the phone |
| Typed account-state refusals (MOB-AUTHPAY) | `accounts/account_status_refusal.py`, `authentication_device.py`, `surface_policy.py`, `authentication.py` | `401 account_suspended` / `account_restricted` on web and native sessions; `403 email_verification_required` for a verification-only session |
| Android credential sharing (MOB-AUTHPAY) | `accounts/mobile_associations.py` | `assetlinks.json` adds `common.get_login_creds`, the Android twin of the iOS `webcredentials` entry |
| Native GitHub sign-in (MOB-AUTH2, 358 A) | `accounts/github_native.py`, `views_github_native.py`, `serializers_github_native.py`, `social_nonces.py` (`device_anchor`), `integrations/mobile_link_contract.py`, `accounts/mobile_associations.py` | PKCE code exchange on the social nonce ledger; the AASA claims `/app/auth/github/callback` on the primary host |
| Native passkeys (MOB-AUTH2, 358 B) | `accounts/passkeys/native.py`, `passkeys/native_login.py`, `views_device_passkey.py`, `passkeys/services.py`, `passkeys/assertion.py`, `passkeys/views.py`, migration `accounts/0062_device_grant_passkey_login` | device passkey sign-in; registration, rename, remove and re-authentication from a device session |
| Decision 260 at the session boundary (MOB-AUTH2, 358 C) | `accounts/restricted_admission.py`, `authentication.py`, `authentication_device.py`, `surface_policy.py`, `session_issuance.py`, `services_browser_logout.py`, `credential_revocation.py`, `makerspaces/member_usage_views.py` | restricted/suspended accounts reach their own charges and sign-out, nothing else |

Authority is unchanged: no role, scope, MFA or module check was loosened, and a mismatch between the header
and the object's makerspace still answers 403.

## Auth: sign-in on mobile (progress record)

Verified in the schema and code:
- Native sign-in is the device family: `POST /auth/device/attestation-challenge`, `POST /auth/device/login`
  (password, phone, social with an attested device; `authority=member|staff|event`), `POST /auth/device/refresh`
  (30/min), `POST /auth/device/logout`, `GET /auth/device/grants`, `DELETE /auth/device/grants/{grant_id}`,
  `POST /auth/device/staff-grant`, `POST /auth/device/event-grant`, `GET /auth/devices`, `DELETE /auth/devices/{device_id}`.
  Throttles: attestation 5/min, login 5/min per client and 10/hour per user, refresh 30/min, push device
  registration 10/min. Throttled calls answer 429 with `Retry-After`.
- Staff and event grants require MFA verified at sign-in (`mfa_source=verified`). MFA routes: `GET|POST
  /auth/mfa`, `/auth/mfa/enroll`, `/confirm`, `/verify`, `/recovery`, `/disable`, `/passkey/options`.
- Username rule: an account without a handle gets `403 {"code":"handle_required"}` on any
  state-changing call except sign-out, refresh, handle choice, `GET /handles/check`, email verification, password
  change/reset, MFA, passkeys, re-authentication and account deletion. `GET /auth/me` carries `handle`,
  `handle_required`, `handle_suggestion`.
- The browser push routes under `/notifications/browser-firebase/` refuse native grants; push for apps is
  `POST /integrations/push/devices` (register) and the device detail route (unregister).
- Cookie refresh and `GET /auth/browser-state` are browser-only; the native equivalent is the device refresh
  token.

Status per item (lane MOB-AUTHPAY, 2026-11-12). "ok" = already worked natively, now proven by a test through a
native token; "fixed" = changed in this pass; "exception" = deliberately not native; "open" = not done, reason
given. New tests: `backend/tests/api_r2/test_native_auth_0120.py`.

| Item | Status | Native contract and proof |
|---|---|---|
| Email + password | ok | `device/attestation-challenge` then `device/login` (`username` or email, `password`, `authority`). Gated by the password switch (staff exempt). Tests: `tests/accounts/test_device_auth.py`, `test_login_methods_p10.py::test_password_off_also_blocks_device_login`. |
| Email code for an unusual sign-in (login code) | ok | A new device or network on an account with email gets `200 {mfa_required:true, purpose:"risk", factors:["email_code"], challenge}` instead of tokens; finish at `POST /auth/mfa/verify {challenge, code, factor:"email_code"}`, which returns device tokens. Resend: `POST /auth/login-code/resend`. There is no standalone magic-link sign-in on web or native. Test: `test_unusual_native_sign_in_is_finished_by_the_emailed_code`. |
| Phone OTP | ok | `POST /auth/phone/login/start` and `/confirm` with `delivery:"device"` plus challenge and attestation; always a member grant. Gated by the phone switch. Tests: `tests/accounts/test_phone_device_login_m1a.py`. |
| Google, Apple, OIDC | ok | Native ID-token exchange: `POST /auth/social/nonce {provider, surface, delivery, client_platform, challenge?}`, then `POST /auth/social/google`, `POST /auth/social/apple` or `POST /auth/social/oidc/{slug}` with `id_token`, `nonce`, `surface:"member"`, `delivery:"device"`, `client_platform`, and challenge plus attestation for a first grant. Same switches and account-linking rules as web. Tests: `tests/accounts/test_social_first_grant.py`, `test_social_auth.py::test_device_social_login_reuses_attested_device_grant_format`, `test_native_config_m1a.py`. |
| GitHub | built (MOB-AUTH2) | Native authorization code + PKCE, decision 358 A. 1) The app makes a PKCE pair (`code_verifier` 43-128 chars, `code_challenge` = base64url(SHA-256), no padding). 2) `POST /auth/social/github/device/authorize {client_platform, code_challenge, code_challenge_method:"S256", challenge?}` (no `Origin`/cookies; `challenge` = an unspent attestation challenge for a first grant, omitted when the request carries the device bearer) returns `{authorization_url, state, redirect_uri, expires_in}`. 3) Open `authorization_url` in `ASWebAuthenticationSession` / Custom Tabs; GitHub redirects to `redirect_uri` = `https://<PUBLIC_APP_BASE_URL host>/app/auth/github/callback?code=...&state=...`, an HTTPS universal link / Android App Link (never a custom scheme). 4) `POST /auth/social/github/device {code, state, code_verifier, client_platform, challenge?, attestation?, app_version?}` answers like the Google/Apple device exchange: tokens + `device_grant` + `device_trust`, or the MFA challenge shape for a person MFA is mandatory for. The state is a one-time row in the social nonce ledger bound to the device (grant or attestation challenge) and to the code challenge: a replay or another device's state is refused (401 `social_invalid`, or 409 `social_device_restart_required` once a first-grant challenge is burned); a wrong verifier is refused 401 without spending the state. Switch off or unconfigured: 404 `social_unavailable`. Same account linking, verified-primary-email rule and audits as web. Throttles `social_nonce` 10/min (start), `social_login` 10/min (exchange). Tests: `tests/accounts/test_native_github_0120.py`. If the app link does not open the app, the browser shows a fallback page at that path ("Open in the Space Works app", a retry that re-opens the same link, and web sign-in); it never shows or sends the code and loads no analytics. Owner action: the GitHub OAuth App's callback URL must cover `https://<host>/app/auth/github/callback` (registering the host root `https://<host>/` covers web and native). |
| Passkeys (WebAuthn) | built (MOB-AUTH2) | Decision 358 B. The RP ID of every native ceremony is the deployment's public web domain (`PUBLIC_APP_BASE_URL` host, or `PLATFORM_DOMAIN_SUFFIX` under managed hosting), never a request header; the expected origin comes from the attested app: iOS `https://<rp id>`, Android `android:apk-key-hash:<base64url SHA-256 of the signing cert>`. The association files bind it: `/.well-known/apple-app-site-association` (`webcredentials`) and `/.well-known/assetlinks.json` (`common.get_login_creds`). Sign-in: `POST /auth/device/attestation-challenge`, then `POST /auth/device/passkey/options {platform, app_id, environment, challenge}` (challenge not spent) returns `{ceremony, options}` (WebAuthn request options, discoverable credentials, `userVerification: required`); then `POST /auth/device/passkey/login {platform, app_id, environment, challenge, attestation, ceremony, credential, app_version?}` returns `{access, refresh, user, device_grant, device_trust}`: a member grant (`login_method:"passkey"`) whose session is MFA-verified (`mfa_method:"passkey"`), so a staff step-up can follow. Registration, rename, remove, list and passkey re-authentication use the web routes (`/auth/passkeys/...`, `/auth/reauth/passkey[/options]`) with the device bearer; adding or removing still needs a recent proof (`recent_reauth_required`) and ends every other session, but the phone keeps its grant and gets `{access, refresh, device_grant}` in the body (no cookie). Errors: 400 `passkey_failed` / `rp_id_unavailable`, 403 `passkeys_unavailable` / `recent_reauth_required`, 401 bad attestation challenge, 426, 429 (`passkey_options` 30/min, `device_login` 5/min). The second factor of a native PASSWORD sign-in offers `passkey` too (decision 361): `POST /auth/mfa/passkey/options {challenge}` (no `Origin`) then `POST /auth/mfa/verify {challenge, factor:"passkey", webauthn:{ceremony, credential}}`. Android accepts every active signer on the approved registration (key rotation safe). Under managed hosting the RP ID is the platform suffix, whose host also serves the association files. Tests: `tests/accounts/test_native_passkeys_0120.py`. |
| Sign-up, email verification | ok + fixed | `POST /auth/member-sign-up` (generic answer, no tokens), then device login; the session is verification-only until `POST /auth/email-verification/confirm {code}` with the device bearer, after which the same session is a full member session. A member API before that now answers `403 {code:"email_verification_required"}` (fixed: was untyped). Test: `test_sign_up_and_email_verification_complete_without_a_browser`. |
| Username check | ok | `GET /handles/check` is anonymous (no bearer, no header). |
| Password reset | ok | `POST /auth/forgot-password {email}` (uniform acknowledgement; 503 `recovery_unavailable` when email is off), then `POST /auth/reset-password {email, code, new_password}`; no browser or cookie. |
| Change password | ok | `POST /auth/change-password` with the bearer; it ends every session, the phone's included (same as web), so sign in again with the new password. Test: `test_change_password_from_the_phone_signs_every_session_out`. |
| Change email | ok | `POST /auth/email-change {email}` after a recent proof (`recent_reauth_required`) mails a link to the new address, valid for one hour (503 `email_unavailable` when email is off). The link opens a web page; an app that takes the link over sends its token from the same signed-in account: `POST /auth/email-change/confirm {token}` answers `{email, signed_out}` and ends every session, the phone's included; a link that no longer works answers 400 `email_change_link_invalid`. |
| MFA enrolment, recovery codes | ok | `/auth/mfa/enroll`, `/confirm`, `/recovery`, `/disable` work on the device grant. Test: `test_native_settings_mfa_link.py::test_member_enrolls_authenticator_on_the_same_device_grant`. |
| MFA at sign-in | ok | `200 {mfa_required:true, enrollment_required, challenge, expires_in, purpose, factors}`; finish at `/auth/mfa/verify` with a TOTP or recovery code. Tests: `test_mfa_login_protocols.py::test_native_login_waits_for_mfa_then_preserves_device_delivery`, `test_recovery_code_finishes_a_native_mfa_sign_in`. Staff and event grants refuse a session without verified MFA. |
| Step-up for sensitive actions | ok | Sensitive actions answer `403 {code:"recent_reauth_required"}`; prove it at `POST /auth/reauth` (or the phone and provider variants under `/auth/reauth/...`) and retry. There is no separate `step_up_required` code. Test: `test_native_settings_mfa_link.py::test_member_links_provider_from_device_after_reauth`. |
| Refresh, rotation, reuse detection | ok | `POST /auth/device/refresh`; replaying an old refresh token revokes the whole grant. Test: `test_device_auth.py::test_refresh_reuse_revokes_entire_device_grant`. |
| Logout this device, sessions, revoke one | ok | `POST /auth/device/logout`, `GET /auth/device/grants`, `DELETE /auth/device/grants/{id}` (204), `POST /auth/logout-all`. Tests: `tests/stage4/test_s4c_logout.py`, `test_logout_all_m1g.py`, `test_revoking_one_device_ends_only_that_device`. |
| Revocation on password change, suspension, restriction | ok + fixed | Every request re-checks the grant, the credential generation and `access_status`. A restricted or suspended account now gets `401 {code:"account_restricted"}` or `401 {code:"account_suspended"}` (fixed: was an untyped 401 indistinguishable from an expired session); web sessions get the same codes. Tests: `test_suspended_or_restricted_account_gets_a_typed_401`, `test_device_auth.py::test_password_invalidation_revokes_native_access`. |
| Restricted or suspended account pays its own charges (decision 260) | built (MOB-AUTH2) | Decision 358 C, web and native alike. A restricted or suspended account's browser session or native MEMBER grant still reaches exactly: the own-charge routes (`GET .../payments`, `POST .../checkout`, `POST .../mobile-intent`, `paid-claim`, `refund-request`, `refund-requests/{id}/withdraw`, `GET .../payment-documents`, `.../download-url`), the receipt download (`GET /payment-documents/{id}/download`), the outstanding summary `GET /member/makerspaces/{id}/my-usage` (answers `{usage_available:false, payments}`), the person's own data export (`GET|POST /member/makerspaces/{id}/account/exports`, its detail and download), reading and withdrawing an erasure request that staff recorded, and sign-out (`/auth/logout`, `/auth/logout-all`, `/auth/device/logout`). A restricted (not a suspended) person can also hand back a borrowed tool: read the current loans, upload the return photo and return it. Everything else keeps `401 account_restricted` / `account_suspended`, including `/auth/me`: show a "your account is restricted; you can still pay what you owe" screen with the charges list. A staff or event grant of such an account reaches nothing; a REVOKED member stays refused (403). Since decision 361 such a person may also sign in (every door, every factor rule unchanged) and refresh, always as a MEMBER grant; the sign-in and refresh payloads carry `user.account_status` (`active|restricted|suspended`), so route to the pay-what-you-owe screen when it is not `active`. A staff step-up (`authority=staff`, `device/staff-grant`, `device/event-grant`) is refused. Code: `apps/accounts/restricted_admission.py`, migration `accounts/0063_restricted_member_device_grants`. Tests also in `tests/api_r2/test_restricted_sign_in_0120.py`. Tests: `tests/api_r2/test_restricted_own_charges_0120.py`. |
| Push device register / unregister | ok | `POST /integrations/push/devices`, `DELETE /integrations/push/devices/{id}`. Tests: `tests/test_native_push.py`. |
| Account export, deletion | ok | Export is per makerspace on web and native: `member/makerspaces/{id}/account/exports[/{uuid}[/download]]`. Deletion: `POST /auth/account/deletion` after a recent proof (`recent_reauth_required`). Test: `test_reauth_proof_m1d.py::test_attested_device_proof_is_family_bound_and_revoked_on_deletion`. |
| 429 and enumeration | ok | Sign-in doors throttle with `429` + `Retry-After`; an unknown account and a wrong password get the same `401`. Tests: `test_native_sign_in_door_answers_429_with_retry_after`, `test_unknown_account_and_wrong_password_get_the_same_refusal`, `test_phone_device_login_m1a.py::test_device_start_ack_is_uniform_for_invalid_challenges_and_unknown_numbers`. |
| Platform (superadmin) | exception | Web-only by owner decision 356; the superadmin's optional MFA and any platform step-up are web-only too. |

`GET /config` (anonymous) says which doors a deployment enables: `password_login`, `social_auth`, `phone_login`, `passkeys_enabled`,
`self_registration`, `member_accounts`, and `native` for the app's own settings.

## Payments on mobile (progress record)

Verified:
- `POST /member/makerspaces/{makerspace_id}/payments/{payment_id}/mobile-intent` (operationId
  `api_v1_member_makerspaces_payments_mobile_intent_create`) is native-only (attested device token, selected
  makerspace). Response `MobilePaymentIntentResponse`, discriminated by `vendor`:
  Stripe `{vendor:"stripe", payment_id, client_secret, publishable_key, customer_id?, ephemeral_key?}` for the
  PaymentSheet; Razorpay `{vendor:"razorpay", payment_id, key_id, order_id, amount_minor, currency, name,
  description}` for the native checkout. Only the publishable key or key id is returned, never a secret key
  (covered by a test).
- Refusals the app can render: 404 not your pending charge; 503 `{code:"payments_unavailable"}` when the
  charge has no live online rail or the provider is down (pay at the desk instead); 409
  `payment_rail_conflict` (a hosted checkout already exists), `payment_settlement_pending` (your offline payment awaits
  staff), or the platform rail-limit code; 429 throttled. No path raises a 500.
- Own charges: `GET /member/makerspaces/{id}/payments` (`MemberPayment`: `status`, `due_state`,
  `online_payment_available`, `offline_collection`, `settlement`, and `not_payable_reason`: show this text and no way to
  pay when it is not blank). Poll it after the sheet closes: the status
  flips when the provider webhook lands (webhooks are server to server and not for the app). Offline claims:
  `POST .../payments/{id}/paid-claim`; refunds: `refund-request`, `refund-suggestion`, `refund-requests/{id}/withdraw`.
  Documents and receipts: `GET .../payment-documents` and `.../{document_id}/download-url` (short-lived URL).
  Hosted checkout (`.../checkout`, `/public/pay/{token}/checkout`) returns a URL to open in the system browser.
- Staff on a phone (native staff grant): record a manual settlement (`POST .../payments/{id}/mark-offline`,
  `amend-settlement`, body `PaymentOffline.settlement` with method, reference, received date), refunds (`refund`,
  `refund-offline`, `release-deposit`, refund cases), ledger and reconciliation (`/admin/makerspace/{id}/ledger`,
  `/payments`), pay links. All keep the web authority checks. Stripe Connect onboarding
  (`POST .../payment-settings/connect/onboard`) returns `{authorize_url}`, a Stripe OAuth URL that must open in a
  browser; its callback is a browser redirect.
- The platform has no stored-value wallet or top-up. "Wallet" in the API means Apple/Google pass files.

Status per item (lane MOB-AUTHPAY, 2026-11-12). New tests: `backend/tests/api_r2/test_native_payments_0120.py`.

| Item | Status | Native contract and proof |
|---|---|---|
| `mobile-intent` idempotency | ok | A repeat call for the same charge returns the same intent; the provider create runs once with key `payment-mobile-intent-{id}`, then the stored intent id (Razorpay: the stored order or a receipt lookup) is reused. Tests: `test_repeat_mobile_intent_returns_the_same_intent_and_creates_it_once`, `tests/payments/test_native_contract_m1c.py`, `test_mobile_razorpay_orders.py`. |
| SCA / `requires_action` | ok (client side) | 3-D Secure runs inside the Stripe PaymentSheet or Razorpay checkout; the server keeps no SCA state. After the sheet closes, poll `GET /member/makerspaces/{id}/payments` until the row's `status` leaves `pending` (`paid_online` once the provider webhook lands; `gateway_poll` is the fallback). Test: `test_webhook_settles_the_native_intent_and_the_member_list_shows_it_paid`. |
| `customer_id`, `ephemeral_key` | note | Declared optional in `MobilePaymentIntentResponse` but not returned today (no saved Stripe customers); build the PaymentSheet without them. |
| Account-only borrower | fixed | A borrower with no membership can now select the space with `X-Makerspace-Id` for the own-charge routes only (usage summary, history, checkout, mobile-intent, paid-claim, refund request and withdraw, documents, document URL), exactly when `member_may_see_own_charges` admits them. Before, the header was refused and `mobile-intent` was unreachable for them although the web checkout worked. Every other member route still answers 403. Code: `apps/makerspaces/origin_scope_own_charges.py`. Tests: `test_account_only_borrower_reads_and_is_told_to_pay_an_unclaimed_charge_at_the_desk`, `test_borrower_selection_stays_narrow`. |
| REVOKED member | ok | Reads and pays their own old charges on the phone as on web (decision 2382), through the own-charge routes only; a refund request and every other member route still answer 403. Test: `test_removed_member_reads_their_own_debt_on_the_phone`. |
| Outstanding per currency, history | ok | `membership_dues.outstanding_by_currency` on `GET /member/makerspaces/{id}/activity` (membership module) and `/my-usage`; the full list at `/payments`. |
| Receipts | ok | `GET .../payment-documents/{id}/download-url` returns `{url, expires_in:300}`; `GET` that relative URL with the bearer (no header) streams the PDF. The link is bound to the user. Test: `test_receipt_downloads_with_the_bearer_token_alone`. |
| Wallet | note | No stored-value wallet; "wallet" means Apple/Google pass files. |
| Membership fee, renewal, prepaid jobs, event fees | ok | All are ordinary `Payment` rows paid through the same routes. Membership: `GET .../account/membership`, `POST .../account/cancel`; renewals are raised by the renewal sweep; prepaid jobs by `POST /member/machine-jobs/{id}/approve-quote`; event fees by the ticketing order routes. |
| Unclaimed provider (no gateway) | ok | The row shows `online_payment_available:false`, `checkout_url:""` and `offline_collection`; `mobile-intent` answers `503 {code:"payments_unavailable"}`: show "pay at the desk". Test: the borrower test above. |
| Rail off or tombstoned | ok | `payments` module off, or the rail removed at runtime: `mobile-intent` answers `404 {code:"module_disabled"}` and the list still reads. Module on without a working provider: `503 payments_unavailable`. Rail tombstoned at deploy: the pay routes do not exist (404, no code) and the list shows `online_payment_available:false`; treat every 404 on `mobile-intent` as "pay at the desk". No 500 path. Tests: `test_rail_removed_from_the_runtime_answers_the_module_gate_404_not_500`, `test_module_on_but_no_provider_credentials_answers_typed_503_not_500`, `tests/tombstone/test_payments_removed_surfaces.py`. |
| Staff: manual settlement, ledger, refunds | ok | Native staff grant + `X-Makerspace-Id`: `GET /admin/makerspace/{id}/payments`, `POST .../payments/{id}/mark-offline` and `amend-settlement` (`{settlement:{method, reference, received_at}}`; each amendment is a new `ManualSettlement` row linked by `amends`), `refund`, `refund-offline`, `release-deposit`; the same actions as web (`RECORD_PAYMENT`, `VIEW_FINANCE` or the subject action). Member grants and header-less staff grants are refused. Tests: `test_native_staff_records_and_amends_a_manual_settlement_with_web_authority`, `test_staff_payment_routes_refuse_member_grants_and_headerless_staff_grants`. |
| Stripe Connect onboarding | exception | `POST /admin/makerspace/{id}/payment-settings/connect/onboard` (space manager, `payments` module, only where the platform hosts other spaces; asks for a recent proof) returns `{authorize_url}`, a Stripe OAuth URL the app opens in the system browser; the callback is a browser redirect. |
| Secrets | ok | Only the publishable key or Razorpay key id is returned. Tests: `test_native_contract_m1c.py::test_razorpay_native_response_has_checkout_parameters_without_secrets`, `test_repeat_mobile_intent_returns_the_same_intent_and_creates_it_once`. |

## Progress, open items and how to continue

Done: native admission analysis; the route-resolution fixes above; tests in
`backend/tests/api_r2/test_native_mobile_0120.py`; the generated tables below; PRD sections.

Open, in priority order:
1. ~~Staff routes whose makerspace could not be resolved~~ Resolved (MOB-STAFF). What is still `web-only` in the staff
   table is so on purpose, and the row gives the reason: organization consoles (organization-derived authority is cut for
   native sessions: `_delegated` returns False and RBAC drops organization grants, so there is no makerspace to select),
   what was paid to other people and private answers (403 `full_session_required`, decisions 224c and 2462), sponsor
   management, the event-role review desk, and the older staff lists by role under `/admin/users/`.
   `backend/tests/api_r2/test_native_staff_registry_0120.py` reads the web app's sources and fails the build when a
   staff route the web app calls has no lookup and is not declared in `NATIVE_STAFF_WEB_ONLY`.
2. ~~The auth items marked "open" above~~ Resolved (MOB-AUTH2, decision 358): native GitHub sign-in and native
   passkeys are built, and decision 260 (restricted/suspended accounts pay their own charges) is enforced at the
   session boundary on web and native. Decision 361 closed the follow-ups: restricted sign-in and refresh, the
   GitHub fallback page, rotation-safe Android passkey origins, the passkey second factor on native password
   sign-in, and association files on the managed-hosting suffix host.
3. ~~Operation ids ending in `_2`~~ Resolved: none is left. Operation ids are stable names to generate a client from.
4. API change in 1.0.0: `GET /public/{slug}/spaces/` (public bookable spaces) is now paginated
   (`{count, next, previous, results}`, 24 per page) instead of a bare array. Native clients must page through it
   by following `next`, like every other list endpoint.

### How the tables are kept true

`backend/tests/api_r2/test_mobile_api_document.py` works every row out again from the URL configuration, the permission
classes, the session checks in each view's code and the OpenAPI snapshot, and fails when a row differs, is missing or names
a route that is gone. It also checks the routes, field lists, error codes and tests named in the text above. After a
change to a route, run it once with `MOBILE_API_WRITE=1`: it writes the tables. Then read the difference: a row that turns
`web-only`, or from `web-only` to `ok`, is a change of access and needs its decision.

## Full parity table: every operation an app can meet

Look an operation up by its `operationId` in `frontend/openapi-schema.json` (or `/api/v1/docs/`) for the fields of its
request and answer and its error codes; the schema is checked against the code. Paths are below `/api/v1`. Superadmin
operations are left out: a superadmin never holds a phone token (decision 356).

Status:
- `ok`: a phone's token may call it, with the same checks as the web session (role, scope, module, ownership).
- `web-only`: a phone's token is refused, or the route only makes sense in a browser; the note says why.
- `n/a`: no account token at all: a station, a display or a provider calls it, or it is a public read (the note says so).

Notes on `ok` rows:
- `H`: takes `X-Makerspace-Id`. Staff routes always need it, and a native staff grant. Member routes accept it; only
  `mobile-intent` requires it.
- `H?`: as `H`, and the same makerspace must also be named in the query (`makerspace`, on some routes `makerspace_id`).
- `-`: send no `X-Makerspace-Id`.
- `S`: always asks for a recent proof: 403 `recent_reauth_required`, then `POST /auth/reauth`. `S?`: only in some cases,
  for example when a secret is written.
- `P`: amounts paid to people are left out, or that part is refused, outside a browser session.

In `POST /auth/account-merge/{intent_id}/prove` the passkey proof needs the web page's origin as well; an app uses the
authenticator code or the e-mailed codes.

### Member and public (787)

| Method | Path | operationId | Status | Note |
|---|---|---|---|---|
| GET | `/.well-known/apple-app-site-association` | `.well_known_apple_app_site_association_retrieve` | ok | - |
| GET | `/.well-known/assetlinks.json` | `.well_known_assetlinks.json_retrieve` | ok | - |
| POST | `/admin/booking-staff-invites/redeem/` | `api_v1_admin_booking_staff_invites_redeem_create` | web-only | native member sessions never redeem booking staff invites (surface_policy) |
| POST | `/admin/event-staff-invites/redeem/` | `api_v1_admin_event_staff_invites_redeem_create` | ok | S |
| GET | `/api/public/makerspaces/` | `api_public_makerspaces_list` | ok | - |
| GET | `/api/public/{makerspace_slug}/inventory/` | `api_public_inventory_list` | ok | H |
| GET | `/api/public/{makerspace_slug}/inventory/categories/` | `api_public_inventory_categories_list` | ok | H |
| GET | `/api/public/{makerspace_slug}/inventory/{id}/` | `api_public_inventory_retrieve` | ok | H |
| GET | `/api/public/{makerspace_slug}/inventory/{id}/watch/` | `api_public_inventory_watch_retrieve` | ok | H |
| POST | `/api/public/{makerspace_slug}/inventory/{id}/watch/` | `api_public_inventory_watch_create` | ok | H |
| DELETE | `/api/public/{makerspace_slug}/inventory/{id}/watch/` | `api_public_inventory_watch_destroy` | ok | H |
| GET | `/api/public/{makerspace_slug}/stats/` | `api_public_stats_retrieve` | ok | H |
| GET | `/auth/access-token-scopes` | `api_v1_auth_access_token_scopes_retrieve` | ok | - |
| GET | `/auth/access-tokens` | `api_v1_auth_access_tokens_list` | ok | - |
| POST | `/auth/access-tokens` | `api_v1_auth_access_tokens_create` | ok | S |
| DELETE | `/auth/access-tokens/{id}` | `api_v1_auth_access_tokens_destroy` | ok | - |
| POST | `/auth/account-merge/start` | `api_v1_auth_account_merge_start_create` | ok | - |
| POST | `/auth/account-merge/{intent_id}/cancel` | `api_v1_auth_account_merge_cancel_create` | ok | - |
| POST | `/auth/account-merge/{intent_id}/confirm` | `api_v1_auth_account_merge_confirm_create` | ok | S |
| POST | `/auth/account-merge/{intent_id}/passkey-options` | `api_v1_auth_account_merge_passkey_options_create` | web-only | needs the web page's origin; the other proofs work in the app |
| GET | `/auth/account-merge/{intent_id}/preview` | `api_v1_auth_account_merge_preview_retrieve` | ok | - |
| POST | `/auth/account-merge/{intent_id}/prove` | `api_v1_auth_account_merge_prove_create` | ok | - |
| POST | `/auth/account-merge/{intent_id}/resend` | `api_v1_auth_account_merge_resend_create` | ok | - |
| GET | `/auth/account/deletion` | `api_v1_auth_account_deletion_retrieve` | ok | - |
| POST | `/auth/account/deletion` | `api_v1_auth_account_deletion_create` | ok | S |
| POST | `/auth/account/restore/email` | `api_v1_auth_account_restore_email_create` | ok | - |
| POST | `/auth/account/restore/phone` | `api_v1_auth_account_restore_phone_create` | ok | - |
| POST | `/auth/account/restore/social/complete` | `api_v1_auth_account_restore_social_complete_create` | ok | - |
| POST | `/auth/account/restore/social/start` | `api_v1_auth_account_restore_social_start_create` | ok | - |
| GET | `/auth/browser-state` | `api_v1_auth_browser_state_retrieve` | web-only | reads the browser's cookies |
| POST | `/auth/change-password` | `api_v1_auth_change_password_create` | ok | - |
| POST | `/auth/claim/redeem` | `api_v1_auth_claim_redeem_create` | web-only | refresh token in a cookie |
| GET | `/auth/connected-apps` | `api_v1_auth_connected_apps_list` | ok | - |
| DELETE | `/auth/connected-apps/{application_id}` | `api_v1_auth_connected_apps_destroy` | ok | - |
| POST | `/auth/device/attestation-challenge` | `api_v1_auth_device_attestation_challenge_create` | ok | - |
| POST | `/auth/device/event-grant` | `api_v1_auth_device_event_grant_create` | ok | - |
| GET | `/auth/device/grants` | `api_v1_auth_device_grants_list` | ok | H |
| DELETE | `/auth/device/grants/{grant_id}` | `api_v1_auth_device_grants_destroy` | ok | H |
| POST | `/auth/device/login` | `api_v1_auth_device_login_create` | ok | - |
| POST | `/auth/device/logout` | `api_v1_auth_device_logout_create` | ok | H |
| POST | `/auth/device/passkey/login` | `api_v1_auth_device_passkey_login_create` | ok | - |
| POST | `/auth/device/passkey/options` | `api_v1_auth_device_passkey_options_create` | ok | - |
| POST | `/auth/device/refresh` | `api_v1_auth_device_refresh_create` | ok | - |
| POST | `/auth/device/staff-grant` | `api_v1_auth_device_staff_grant_create` | ok | - |
| GET | `/auth/devices` | `api_v1_auth_devices_retrieve` | ok | - |
| DELETE | `/auth/devices/{device_id}` | `api_v1_auth_devices_destroy` | ok | - |
| POST | `/auth/email-change` | `api_v1_auth_email_change_create` | ok | S |
| POST | `/auth/email-change/confirm` | `api_v1_auth_email_change_confirm_create` | ok | - |
| POST | `/auth/email-verification/confirm` | `api_v1_auth_email_verification_confirm_create` | ok | - |
| POST | `/auth/email-verification/resend` | `api_v1_auth_email_verification_resend_create` | ok | - |
| POST | `/auth/forgot-password` | `api_v1_auth_forgot_password_create` | ok | - |
| POST | `/auth/login` | `api_v1_auth_login_create` | web-only | refresh token in a cookie; app: `POST /auth/device/login` |
| POST | `/auth/login-code/resend` | `api_v1_auth_login_code_resend_create` | ok | - |
| POST | `/auth/logout` | `api_v1_auth_logout_create` | web-only | ends the cookie session; app: `POST /auth/device/logout` |
| POST | `/auth/logout-all` | `api_v1_auth_logout_all_create` | ok | H |
| GET | `/auth/me` | `api_v1_auth_me_retrieve` | ok | H |
| PATCH | `/auth/me` | `api_v1_auth_me_partial_update` | ok | H |
| POST | `/auth/member-sign-up` | `api_v1_auth_member_sign_up_create` | ok | - |
| GET | `/auth/mfa` | `api_v1_auth_mfa_retrieve` | ok | - |
| POST | `/auth/mfa` | `api_v1_auth_mfa_create` | ok | - |
| POST | `/auth/mfa/confirm` | `api_v1_auth_mfa_confirm_create` | ok | - |
| POST | `/auth/mfa/disable` | `api_v1_auth_mfa_disable_create` | ok | - |
| POST | `/auth/mfa/enroll` | `api_v1_auth_mfa_enroll_create` | ok | - |
| POST | `/auth/mfa/passkey/options` | `api_v1_auth_mfa_passkey_options_create` | ok | - |
| POST | `/auth/mfa/recovery` | `api_v1_auth_mfa_recovery_create` | ok | - |
| POST | `/auth/mfa/verify` | `api_v1_auth_mfa_verify_create` | ok | - |
| GET | `/auth/oauth/authorize` | `api_v1_auth_oauth_authorize_retrieve` | ok | - |
| POST | `/auth/oauth/authorize` | `api_v1_auth_oauth_authorize_create` | ok | S |
| POST | `/auth/organization-invitations/redeem/` | `api_v1_auth_organization_invitations_redeem_create` | web-only | organization authority stays in the browser |
| GET | `/auth/organizations/self-service/` | `api_v1_auth_organizations_self_service_retrieve` | web-only | organization authority stays in the browser |
| POST | `/auth/organizations/self-service/` | `api_v1_auth_organizations_self_service_create` | web-only | organization authority stays in the browser |
| GET | `/auth/passkeys` | `api_v1_auth_passkeys_retrieve` | ok | - |
| POST | `/auth/passkeys/authenticate/options` | `api_v1_auth_passkeys_authenticate_options_create` | web-only | app: `POST /auth/device/passkey/options` |
| POST | `/auth/passkeys/authenticate/verify` | `api_v1_auth_passkeys_authenticate_verify_create` | web-only | app: `POST /auth/device/passkey/login` |
| POST | `/auth/passkeys/register/options` | `api_v1_auth_passkeys_register_options_create` | ok | S |
| POST | `/auth/passkeys/register/verify` | `api_v1_auth_passkeys_register_verify_create` | ok | S |
| PATCH | `/auth/passkeys/{passkey_id}` | `api_v1_auth_passkeys_partial_update` | ok | S |
| DELETE | `/auth/passkeys/{passkey_id}` | `api_v1_auth_passkeys_destroy` | ok | S |
| DELETE | `/auth/phone` | `api_v1_auth_phone_destroy` | ok | S? |
| POST | `/auth/phone/link/confirm` | `api_v1_auth_phone_link_confirm_create` | ok | S? |
| POST | `/auth/phone/link/start` | `api_v1_auth_phone_link_start_create` | ok | S? |
| POST | `/auth/phone/login/confirm` | `api_v1_auth_phone_login_confirm_create` | ok | - |
| POST | `/auth/phone/login/start` | `api_v1_auth_phone_login_start_create` | ok | - |
| GET | `/auth/reauth` | `api_v1_auth_reauth_retrieve` | ok | H |
| POST | `/auth/reauth` | `api_v1_auth_reauth_create` | ok | H |
| POST | `/auth/reauth/enrollment/confirm` | `api_v1_auth_reauth_enrollment_confirm_create` | web-only | needs the web page's origin |
| POST | `/auth/reauth/enrollment/email` | `api_v1_auth_reauth_enrollment_email_create` | web-only | needs the web page's origin |
| POST | `/auth/reauth/passkey` | `api_v1_auth_reauth_passkey_create` | ok | - |
| POST | `/auth/reauth/passkey/options` | `api_v1_auth_reauth_passkey_options_create` | ok | - |
| POST | `/auth/reauth/phone/confirm` | `api_v1_auth_reauth_phone_confirm_create` | ok | H |
| POST | `/auth/reauth/phone/start` | `api_v1_auth_reauth_phone_start_create` | ok | H |
| POST | `/auth/reauth/social/complete` | `api_v1_auth_reauth_social_complete_create` | ok | - |
| POST | `/auth/reauth/social/factor` | `api_v1_auth_reauth_social_factor_create` | ok | H |
| POST | `/auth/reauth/social/start` | `api_v1_auth_reauth_social_start_create` | ok | - |
| POST | `/auth/refresh` | `api_v1_auth_refresh_create` | web-only | refresh token in a cookie; app: `POST /auth/device/refresh` |
| POST | `/auth/reset-password` | `api_v1_auth_reset_password_create` | ok | - |
| POST | `/auth/security-alerts/not-me` | `api_v1_auth_security_alerts_not_me_create` | ok | - |
| POST | `/auth/security-alerts/sign-in` | `api_v1_auth_security_alerts_sign_in_create` | web-only | the e-mailed link opens in the browser, refresh token in a cookie |
| POST | `/auth/social/apple` | `api_v1_auth_social_apple_create` | ok | - |
| POST | `/auth/social/github/authorize` | `api_v1_auth_social_github_authorize_create` | web-only | app: `POST /auth/social/github/device/authorize` |
| POST | `/auth/social/github/callback` | `api_v1_auth_social_github_callback_create` | web-only | app: `POST /auth/social/github/device` |
| POST | `/auth/social/github/device` | `api_v1_auth_social_github_device_create` | ok | - |
| POST | `/auth/social/github/device/authorize` | `api_v1_auth_social_github_device_authorize_create` | ok | - |
| POST | `/auth/social/github/link/authorize` | `api_v1_auth_social_github_link_authorize_create` | web-only | needs the web page's origin; app: `POST /auth/social/providers` |
| POST | `/auth/social/google` | `api_v1_auth_social_google_create` | ok | - |
| POST | `/auth/social/hosted/{slug}/exchange` | `api_v1_auth_social_hosted_exchange_create` | web-only | needs the web page's origin |
| POST | `/auth/social/hosted/{slug}/link` | `api_v1_auth_social_hosted_link_create` | web-only | needs the web page's origin |
| POST | `/auth/social/link/callback` | `api_v1_auth_social_link_callback_create` | web-only | needs the web page's origin; app: `POST /auth/social/providers` |
| POST | `/auth/social/nonce` | `api_v1_auth_social_nonce_create` | ok | - |
| POST | `/auth/social/oidc/callback` | `api_v1_auth_social_oidc_callback_create` | web-only | needs the web page's origin; app: `POST /auth/social/oidc/{slug}` |
| POST | `/auth/social/oidc/{slug}` | `api_v1_auth_social_oidc_create` | ok | - |
| POST | `/auth/social/oidc/{slug}/authorize` | `api_v1_auth_social_oidc_authorize_create` | web-only | needs the web page's origin; app: `POST /auth/social/oidc/{slug}` |
| POST | `/auth/social/oidc/{slug}/link/authorize` | `api_v1_auth_social_oidc_link_authorize_create` | web-only | needs the web page's origin; app: `POST /auth/social/providers` |
| GET | `/auth/social/providers` | `api_v1_auth_social_providers_list` | ok | - |
| POST | `/auth/social/providers` | `api_v1_auth_social_providers_create` | ok | S? |
| DELETE | `/auth/social/providers/{provider}` | `api_v1_auth_social_providers_destroy` | ok | S? |
| POST | `/auth/staff-invitations/accept` | `api_v1_auth_staff_invitations_accept_create` | ok | - |
| POST | `/auth/walk-in-contact/confirm` | `api_v1_auth_walk_in_contact_confirm_create` | ok | - |
| GET | `/backups/download/{archive_id}/{token}` | `api_v1_backups_download_retrieve` | ok | - |
| GET | `/backups/selfhost-moves/{id}/{token}` | `api_v1_backups_selfhost_moves_retrieve` | ok | - |
| GET | `/bootstrap` | `api_v1_bootstrap_retrieve` | n/a | public read: call it without a token, with `?slug=` |
| GET | `/config` | `api_v1_config_retrieve` | ok | - |
| GET | `/data-exports/download/{job_id}/{token}` | `api_v1_data_exports_download_retrieve` | ok | - |
| GET | `/discover/events/organizers/` | `api_v1_discover_events_organizers_retrieve` | ok | - |
| GET | `/discover/legal/{page}/` | `api_v1_discover_legal_retrieve` | ok | - |
| GET | `/discover/{kind}/` | `api_v1_discover_retrieve` | ok | - |
| GET | `/embed/{makerspace_slug}/{kind}/{public_token}/` | `embed_by_kind_and_token_retrieve` | ok | H |
| GET | `/embed/{makerspace_slug}/{public_token}/` | `embed_by_token_retrieve` | ok | H |
| GET | `/handles/check` | `api_v1_handles_check_retrieve` | ok | - |
| POST | `/integrations/makerspace/{makerspace_id}/bounce-webhook` | `api_v1_integrations_makerspace_bounce_webhook_create` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/personal/challenges/{challenge_id}/verify` | `api_v1_integrations_makerspace_personal_challenges_verify_create` | ok | H |
| GET | `/integrations/makerspace/{makerspace_id}/personal/deliveries` | `api_v1_integrations_makerspace_personal_deliveries_retrieve` | ok | H |
| GET | `/integrations/makerspace/{makerspace_id}/personal/endpoints` | `api_v1_integrations_makerspace_personal_endpoints_retrieve` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/personal/endpoints/start` | `api_v1_integrations_makerspace_personal_endpoints_start_create` | ok | H |
| DELETE | `/integrations/makerspace/{makerspace_id}/personal/endpoints/{id}` | `api_v1_integrations_makerspace_personal_endpoints_destroy` | ok | H |
| GET | `/integrations/makerspace/{makerspace_id}/personal/preferences` | `api_v1_integrations_makerspace_personal_preferences_retrieve` | ok | H |
| PUT | `/integrations/makerspace/{makerspace_id}/personal/preferences` | `api_v1_integrations_makerspace_personal_preferences_update` | ok | H |
| GET | `/integrations/notification-media/{token}.pdf` | `api_v1_integrations_notification_media_.pdf_retrieve` | ok | H |
| POST | `/integrations/push/devices` | `api_v1_integrations_push_devices_create` | ok | H |
| DELETE | `/integrations/push/devices/{device_id}` | `api_v1_integrations_push_devices_destroy` | ok | H |
| GET | `/live/` | `api_v1_live_retrieve` | ok | - |
| GET | `/me/messaging` | `api_v1_me_messaging_retrieve` | ok | H? |
| POST | `/me/messaging/consent` | `api_v1_me_messaging_consent_create` | ok | H? |
| GET | `/member/adapter-artifacts/requests/{request_id}` | `api_v1_member_adapter_artifacts_requests_retrieve` | ok | H |
| GET | `/member/adapter-artifacts/{id}/url` | `api_v1_member_adapter_artifacts_url_retrieve` | ok | H |
| GET | `/member/adapter-detections/requests/{request_id}` | `api_v1_member_adapter_detections_requests_retrieve` | ok | H |
| POST | `/member/adapter-watch/requests/{request_id}` | `api_v1_member_adapter_watch_requests_create` | ok | H |
| DELETE | `/member/adapter-watch/{id}` | `api_v1_member_adapter_watch_destroy` | ok | H |
| GET | `/member/adapter-watch/{id}/frame` | `api_v1_member_adapter_watch_frame_retrieve` | ok | H |
| GET | `/member/adapter-watch/{id}/signal` | `api_v1_member_adapter_watch_signal_retrieve` | ok | H |
| POST | `/member/adapter-watch/{id}/signal` | `api_v1_member_adapter_watch_signal_create` | ok | H |
| POST | `/member/adapter-watch/{id}/talk` | `api_v1_member_adapter_watch_talk_create` | ok | H |
| GET | `/member/archived-payments` | `api_v1_member_archived_payments_list` | ok | - |
| GET | `/member/card-jobs/{id}` | `api_v1_member_card_jobs_retrieve` | ok | - |
| GET | `/member/card-jobs/{id}/result` | `api_v1_member_card_jobs_result_retrieve` | ok | - |
| GET | `/member/cards` | `api_v1_member_cards_list` | ok | - |
| GET | `/member/cards/{kind}/{card_id}/download` | `api_v1_member_cards_download_retrieve` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/email` | `api_v1_member_cards_email_create` | ok | - |
| GET | `/member/cards/{kind}/{card_id}/face` | `api_v1_member_cards_face_retrieve` | ok | - |
| GET | `/member/cards/{kind}/{card_id}/fonts/{family_slug}/{weight}` | `member_card_font_file` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/photo` | `api_v1_member_cards_photo_create` | ok | - |
| PUT | `/member/cards/{kind}/{card_id}/photo` | `api_v1_member_cards_photo_update` | ok | - |
| DELETE | `/member/cards/{kind}/{card_id}/photo` | `api_v1_member_cards_photo_destroy` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/photo/accept` | `api_v1_member_cards_photo_accept_create` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/photo/cleanup` | `api_v1_member_cards_photo_cleanup_create` | ok | - |
| GET | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_retrieve` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_create` | ok | - |
| PUT | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_update` | ok | - |
| PATCH | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_partial_update` | ok | - |
| DELETE | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_destroy` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/photo/discard` | `api_v1_member_cards_photo_discard_create` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/rotate-link` | `api_v1_member_cards_rotate_link_create` | ok | - |
| GET | `/member/cards/{kind}/{card_id}/settings` | `api_v1_member_cards_settings_retrieve` | ok | - |
| PATCH | `/member/cards/{kind}/{card_id}/settings` | `api_v1_member_cards_settings_partial_update` | ok | - |
| POST | `/member/cards/{kind}/{card_id}/wallet/{platform}` | `api_v1_member_cards_wallet_create` | ok | - |
| GET | `/member/event-payouts/` | `api_v1_member_event_payouts_list` | web-only | 403 `full_session_required`: browser only |
| GET | `/member/event-payouts/{obligation_id}/` | `api_v1_member_event_payouts_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/member/event-payouts/{obligation_id}/payee-files/` | `api_v1_member_event_payouts_payee_files_list` | web-only | 403 `full_session_required`: browser only |
| POST | `/member/event-payouts/{obligation_id}/payee-files/` | `api_v1_member_event_payouts_payee_files_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/member/event-payouts/{obligation_id}/payee-files/{asset_id}/` | `api_v1_member_event_payouts_payee_files_retrieve` | web-only | 403 `full_session_required`: browser only |
| DELETE | `/member/event-payouts/{obligation_id}/payee-files/{asset_id}/` | `api_v1_member_event_payouts_payee_files_destroy` | web-only | 403 `full_session_required`: browser only |
| POST | `/member/event-payouts/{obligation_id}/payee-files/{asset_id}/complete/` | `api_v1_member_event_payouts_payee_files_complete_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/member/event-payouts/{obligation_id}/payee/` | `api_v1_member_event_payouts_payee_retrieve` | web-only | 403 `full_session_required`: browser only |
| PUT | `/member/event-payouts/{obligation_id}/payee/` | `api_v1_member_event_payouts_payee_update` | web-only | 403 `full_session_required`: browser only |
| DELETE | `/member/event-payouts/{obligation_id}/payee/` | `api_v1_member_event_payouts_payee_destroy` | web-only | 403 `full_session_required`: browser only |
| POST | `/member/event-payouts/{obligation_id}/payee/reveal/` | `api_v1_member_event_payouts_payee_reveal_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/member/event-registrations/{id}/ticket` | `api_v1_member_event_registrations_ticket_retrieve` | ok | H |
| POST | `/member/event-speaker-claims/` | `api_v1_member_event_speaker_claims_create` | ok | - |
| GET | `/member/events/{id}/attendance/` | `api_v1_member_events_attendance_retrieve` | ok | - |
| POST | `/member/events/{id}/attendance/` | `api_v1_member_events_attendance_create` | ok | - |
| GET | `/member/events/{id}/crew-signup/` | `api_v1_member_events_crew_signup_retrieve` | ok | - |
| POST | `/member/events/{id}/crew-signup/` | `api_v1_member_events_crew_signup_create` | ok | - |
| POST | `/member/events/{id}/crew-signup/withdraw/` | `api_v1_member_events_crew_signup_withdraw_create` | ok | - |
| POST | `/member/id-programme-invites/accept` | `api_v1_member_id_programme_invites_accept_create` | ok | - |
| GET | `/member/issues` | `api_v1_member_issues_list` | ok | - |
| POST | `/member/issues` | `api_v1_member_issues_create` | ok | - |
| GET | `/member/issues/loan-items` | `api_v1_member_issues_loan_items_list` | ok | - |
| POST | `/member/issues/photos` | `api_v1_member_issues_photos_create` | ok | - |
| GET | `/member/machine-jobs` | `api_v1_member_machine_jobs_list` | ok | H? |
| GET | `/member/machine-jobs/{id}` | `api_v1_member_machine_jobs_retrieve` | ok | H |
| POST | `/member/machine-jobs/{id}/approve-quote` | `api_v1_member_machine_jobs_approve_quote_create` | ok | H |
| POST | `/member/machine-jobs/{id}/consumables` | `api_v1_member_machine_jobs_consumables_create` | ok | H |
| POST | `/member/machine-jobs/{id}/decline-quote` | `api_v1_member_machine_jobs_decline_quote_create` | ok | H |
| POST | `/member/machine-jobs/{id}/resubmit` | `api_v1_member_machine_jobs_resubmit_create` | ok | H |
| GET | `/member/machine-service/requests/by-token/{public_token}/owner` | `api_v1_member_machine_service_requests_by_token_owner_retrieve` | ok | H |
| POST | `/member/machine-service/requests/{id}/cancel` | `api_v1_member_machine_service_requests_cancel_create` | ok | H |
| GET | `/member/machine-sessions` | `api_v1_member_machine_sessions_list` | ok | H? |
| POST | `/member/machine-sessions/{id}/stop` | `api_v1_member_machine_sessions_stop_create` | ok | H |
| GET | `/member/machine-type-documents/{id}/url` | `api_v1_member_machine_type_documents_url_retrieve` | ok | H |
| GET | `/member/machines/{machine_id}/session` | `api_v1_member_machines_session_retrieve` | ok | H |
| POST | `/member/machines/{machine_id}/sessions/start` | `api_v1_member_machines_sessions_start_create` | ok | H |
| POST | `/member/machines/{machine_id}/supervised-sessions` | `api_v1_member_machines_supervised_sessions_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/account/cancel` | `api_v1_member_makerspaces_account_cancel_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/account/exports` | `api_v1_member_makerspaces_account_exports_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/account/exports` | `api_v1_member_makerspaces_account_exports_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/account/exports/{job_id}` | `api_v1_member_makerspaces_account_exports_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/account/exports/{job_id}/download` | `api_v1_member_makerspaces_account_exports_download_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/account/leave` | `api_v1_member_makerspaces_account_leave_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/account/membership` | `api_v1_member_makerspaces_account_membership_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/account/profile` | `api_v1_member_makerspaces_account_profile_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/account/profile` | `api_v1_member_makerspaces_account_profile_partial_update` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/account/renewal` | `api_v1_member_makerspaces_account_renewal_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/account/renewal` | `api_v1_member_makerspaces_account_renewal_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/account/renewal/photo` | `api_v1_member_makerspaces_account_renewal_photo_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/account/sessions` | `api_v1_member_makerspaces_account_sessions_retrieve` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/account/sessions/{session_id}` | `api_v1_member_makerspaces_account_sessions_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/activity` | `api_v1_member_makerspaces_activity_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/admission` | `api_v1_member_makerspaces_admission_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/admission/export` | `api_v1_member_makerspaces_admission_export_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/admission/files` | `api_v1_member_makerspaces_admission_files_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/admission/files/complete` | `api_v1_member_makerspaces_admission_files_complete_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/admission/files/{asset_id}` | `api_v1_member_makerspaces_admission_files_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/admission/files/{asset_id}/link` | `api_v1_member_makerspaces_admission_files_link_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/admission/form` | `api_v1_member_makerspaces_admission_form_retrieve` | ok | H |
| PUT | `/member/makerspaces/{makerspace_id}/admission/form` | `api_v1_member_makerspaces_admission_form_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/admission/photo` | `api_v1_member_makerspaces_admission_photo_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/admission/{request_id}/cancel` | `api_v1_member_makerspaces_admission_cancel_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/admission/{request_id}/vouch` | `api_v1_member_makerspaces_admission_vouch_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/allowances` | `api_v1_member_makerspaces_allowances_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/borrowing-history` | `api_v1_member_makerspaces_borrowing_history_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/calendar-feeds/{kind}/` | `api_v1_member_makerspaces_calendar_feeds_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/calendar-feeds/{kind}/` | `api_v1_member_makerspaces_calendar_feeds_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/calendar-feeds/{kind}/` | `api_v1_member_makerspaces_calendar_feeds_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/certificate-approvals/` | `api_v1_member_makerspaces_certificate_approvals_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/certificate-approvals/{signatory_id}/approve/` | `api_v1_member_makerspaces_certificate_approvals_approve_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/certificate-approvals/{signatory_id}/designs/{revision_id}/preview.pdf` | `api_v1_member_makerspaces_certificate_approvals_designs_preview.pdf_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/certificates/` | `api_v1_member_makerspaces_certificates_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/certificates/{id}/holder-name/` | `api_v1_member_makerspaces_certificates_holder_name_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/certificates/{id}/png/` | `api_v1_member_makerspaces_certificates_png_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/certificates/{id}/share-image/` | `api_v1_member_makerspaces_certificates_share_image_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/certifications` | `api_v1_member_makerspaces_certifications_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/collaborative-events/` | `api_v1_member_makerspaces_collaborative_events_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/collaborative-events/{id}/register/` | `api_v1_member_makerspaces_collaborative_events_register_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/consents` | `api_v1_member_makerspaces_consents_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/consents` | `api_v1_member_makerspaces_consents_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/consents` | `api_v1_member_makerspaces_consents_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/day-passes` | `api_v1_member_makerspaces_day_passes_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/day-passes/{product_id}/purchase` | `api_v1_member_makerspaces_day_passes_purchase_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/details` | `api_v1_member_makerspaces_details_retrieve` | ok | H |
| PUT | `/member/makerspaces/{makerspace_id}/details` | `api_v1_member_makerspaces_details_update` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/directory` | `api_v1_member_makerspaces_directory_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/directory/{membership_id}` | `api_v1_member_makerspaces_directory_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/donations` | `api_v1_member_makerspaces_donations_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/donations/{id}/tax-receipt.pdf` | `api_v1_member_makerspaces_donations_tax_receipt.pdf_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/erasure-requests` | `api_v1_member_makerspaces_erasure_requests_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/erasure-requests` | `api_v1_member_makerspaces_erasure_requests_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/erasure-requests/{request_id}/withdraw` | `api_v1_member_makerspaces_erasure_requests_withdraw_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-calendar-feed/` | `api_v1_member_makerspaces_event_calendar_feed_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/event-calendar-feed/` | `api_v1_member_makerspaces_event_calendar_feed_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/event-calendar-feed/` | `api_v1_member_makerspaces_event_calendar_feed_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-certificates/{id}/download/` | `api_v1_member_makerspaces_event_certificates_download_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-history/` | `api_v1_member_makerspaces_event_history_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/calendar.ics` | `api_v1_member_makerspaces_event_registrations_calendar_feed_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/answers/` | `api_v1_member_makerspaces_event_registrations_answers_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/answers/` | `api_v1_member_makerspaces_event_registrations_answers_partial_update` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/calendar.ics` | `api_v1_member_makerspaces_event_registrations_calendar_by_registration_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/cancel/` | `api_v1_member_makerspaces_event_registrations_cancel_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/change-type/` | `api_v1_member_makerspaces_event_registrations_change_type_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/equipment/` | `api_v1_member_makerspaces_event_registrations_equipment_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/feedback/` | `api_v1_member_makerspaces_event_registrations_feedback_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/feedback/` | `api_v1_member_makerspaces_event_registrations_feedback_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/qr` | `api_v1_member_makerspaces_event_registrations_qr_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/ticket.png` | `api_v1_member_makerspaces_event_registrations_ticket.png_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/ticket/` | `api_v1_member_makerspaces_event_registrations_ticket_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/transfer/` | `api_v1_member_makerspaces_event_registrations_transfer_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/transfer/` | `api_v1_member_makerspaces_event_registrations_transfer_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/event-series/{series_id}/passes/` | `api_v1_member_makerspaces_event_series_passes_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/event-series/{series_id}/passes/` | `api_v1_member_makerspaces_event_series_passes_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{event_id}/orders/` | `api_v1_member_makerspaces_events_orders_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{event_id}/orders/quote/` | `api_v1_member_makerspaces_events_orders_quote_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/application/` | `api_v1_member_makerspaces_events_application_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/events/{id}/application/` | `api_v1_member_makerspaces_events_application_partial_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/application/date-review/` | `api_v1_member_makerspaces_events_application_date_review_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/application/rsvp/` | `api_v1_member_makerspaces_events_application_rsvp_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/application/submit/` | `api_v1_member_makerspaces_events_application_submit_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/application/withdraw/` | `api_v1_member_makerspaces_events_application_withdraw_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/assets/{asset_id}/download/` | `api_v1_member_makerspaces_events_assets_download_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/assets/{asset_id}/preview/` | `api_v1_member_makerspaces_events_assets_preview_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/help-topics/` | `api_v1_member_makerspaces_events_help_topics_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/help/` | `api_v1_member_makerspaces_events_help_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/help/` | `api_v1_member_makerspaces_events_help_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/` | `api_v1_member_makerspaces_events_help_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/cancel/` | `api_v1_member_makerspaces_events_help_cancel_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/comments/` | `api_v1_member_makerspaces_events_help_comments_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/comments/` | `api_v1_member_makerspaces_events_help_comments_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/help/{help_id}/reopen/` | `api_v1_member_makerspaces_events_help_reopen_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/office-hours/` | `api_v1_member_makerspaces_events_office_hours_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/office-hours/bookings/` | `api_v1_member_makerspaces_events_office_hours_bookings_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/office-hours/bookings/{booking_id}/cancel/` | `api_v1_member_makerspaces_events_office_hours_bookings_cancel_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/office-hours/{slot_id}/bookings/` | `api_v1_member_makerspaces_events_office_hours_bookings_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/` | `api_v1_member_makerspaces_events_participant_resumes_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/` | `api_v1_member_makerspaces_events_participant_resumes_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/from-saved/` | `api_v1_member_makerspaces_events_participant_resumes_from_saved_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/` | `api_v1_member_makerspaces_events_participant_resumes_retrieve` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/` | `api_v1_member_makerspaces_events_participant_resumes_destroy` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/abort/` | `api_v1_member_makerspaces_events_participant_resumes_abort_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/complete/` | `api_v1_member_makerspaces_events_participant_resumes_complete_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/participant-resumes/{asset_id}/download/` | `api_v1_member_makerspaces_events_participant_resumes_download_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/peoples-choice/` | `api_v1_member_makerspaces_events_peoples_choice_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/peoples-choice/vote/` | `api_v1_member_makerspaces_events_peoples_choice_vote_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/presentation/` | `api_v1_member_makerspaces_events_presentation_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/events/{id}/presentation/` | `api_v1_member_makerspaces_events_presentation_partial_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/prize-awards/{award_id}/claim/` | `api_v1_member_makerspaces_events_prize_awards_claim_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/prize-awards/{award_id}/claim/remove/` | `api_v1_member_makerspaces_events_prize_awards_claim_remove_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/prize-awards/{award_id}/split/` | `api_v1_member_makerspaces_events_prize_awards_split_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/prize-shares/{share_id}/confirm/` | `api_v1_member_makerspaces_events_prize_shares_confirm_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/prize-shares/{share_id}/decline/` | `api_v1_member_makerspaces_events_prize_shares_decline_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/profile-photo-options/` | `api_v1_member_makerspaces_events_profile_photo_options_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/` | `api_v1_member_makerspaces_events_reimbursement_retrieve` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/` | `api_v1_member_makerspaces_events_reimbursement_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/award/accept/` | `api_v1_member_makerspaces_events_reimbursement_award_accept_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/award/decline/` | `api_v1_member_makerspaces_events_reimbursement_award_decline_create` | ok | H S? |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/claim/` | `api_v1_member_makerspaces_events_reimbursement_claim_retrieve` | ok | H S? |
| PUT | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/claim/` | `api_v1_member_makerspaces_events_reimbursement_claim_update` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/claim/appeal/` | `api_v1_member_makerspaces_events_reimbursement_claim_appeal_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/claim/submit/` | `api_v1_member_makerspaces_events_reimbursement_claim_submit_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/receipt-files/` | `api_v1_member_makerspaces_events_reimbursement_receipt_files_create` | ok | H S? |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/receipt-files/{asset_id}/` | `api_v1_member_makerspaces_events_reimbursement_receipt_files_retrieve` | ok | H S? |
| DELETE | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/receipt-files/{asset_id}/` | `api_v1_member_makerspaces_events_reimbursement_receipt_files_destroy` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/receipt-files/{asset_id}/complete/` | `api_v1_member_makerspaces_events_reimbursement_receipt_files_complete_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/request/submit/` | `api_v1_member_makerspaces_events_reimbursement_request_submit_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/reimbursement/request/withdraw/` | `api_v1_member_makerspaces_events_reimbursement_request_withdraw_create` | ok | H S? |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/resume-consents/` | `api_v1_member_makerspaces_events_resume_consents_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/resume-consents/` | `api_v1_member_makerspaces_events_resume_consents_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/resume-consents/{consent_id}/revoke/` | `api_v1_member_makerspaces_events_resume_consents_revoke_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/` | `api_v1_member_makerspaces_events_role_applications_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/` | `api_v1_member_makerspaces_events_role_applications_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/` | `api_v1_member_makerspaces_events_role_applications_partial_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/date-review/` | `api_v1_member_makerspaces_events_role_applications_date_review_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/decline/` | `api_v1_member_makerspaces_events_role_applications_decline_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/export/` | `api_v1_member_makerspaces_events_role_applications_export_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/submit/` | `api_v1_member_makerspaces_events_role_applications_submit_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/role-applications/{assignment_id}/withdraw/` | `api_v1_member_makerspaces_events_role_applications_withdraw_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/role-postings/` | `api_v1_member_makerspaces_events_role_postings_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/role-postings/{posting_id}/` | `api_v1_member_makerspaces_events_role_postings_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/role-postings/{posting_id}/application/` | `api_v1_member_makerspaces_events_role_postings_application_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/` | `api_v1_member_makerspaces_events_shift_signups_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/{signup_id}/` | `api_v1_member_makerspaces_events_shift_signups_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/{signup_id}/check-in/` | `api_v1_member_makerspaces_events_shift_signups_check_in_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/{signup_id}/check-out/` | `api_v1_member_makerspaces_events_shift_signups_check_out_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/shift-signups/{signup_id}/withdraw/` | `api_v1_member_makerspaces_events_shift_signups_withdraw_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/shifts/` | `api_v1_member_makerspaces_events_shifts_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/shifts/{shift_id}/apply/` | `api_v1_member_makerspaces_events_shifts_apply_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/` | `api_v1_member_makerspaces_events_stage_forms_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/context/` | `api_v1_member_makerspaces_events_stage_forms_context_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/draft/` | `api_v1_member_makerspaces_events_stage_forms_draft_create` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/files/` | `api_v1_member_makerspaces_events_stage_forms_files_create` | ok | H S? |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/files/{asset_id}/` | `api_v1_member_makerspaces_events_stage_forms_files_retrieve` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/files/{asset_id}/` | `api_v1_member_makerspaces_events_stage_forms_files_destroy` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/files/{asset_id}/complete/` | `api_v1_member_makerspaces_events_stage_forms_files_complete_create` | ok | H S? |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/stage-forms/{stage_form_id}/files/{asset_id}/download/` | `api_v1_member_makerspaces_events_stage_forms_files_download_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/stage-responses/{response_id}/` | `api_v1_member_makerspaces_events_stage_responses_retrieve` | ok | H |
| PUT | `/member/makerspaces/{makerspace_id}/events/{id}/stage-responses/{response_id}/` | `api_v1_member_makerspaces_events_stage_responses_update` | ok | H S? |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/stage-responses/{response_id}/submit/` | `api_v1_member_makerspaces_events_stage_responses_submit_create` | ok | H S? |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/team-finder/` | `api_v1_member_makerspaces_events_team_finder_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/team-finder/me/` | `api_v1_member_makerspaces_events_team_finder_me_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/events/{id}/team-finder/me/` | `api_v1_member_makerspaces_events_team_finder_me_partial_update` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/` | `api_v1_member_makerspaces_events_teams_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/` | `api_v1_member_makerspaces_events_teams_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/` | `api_v1_member_makerspaces_events_teams_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/` | `api_v1_member_makerspaces_events_teams_partial_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/accept/` | `api_v1_member_makerspaces_events_teams_accept_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/assets/` | `api_v1_member_makerspaces_events_teams_assets_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/assets/{asset_id}/` | `api_v1_member_makerspaces_events_teams_assets_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/assets/{asset_id}/abort/` | `api_v1_member_makerspaces_events_teams_assets_abort_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/assets/{asset_id}/complete/` | `api_v1_member_makerspaces_events_teams_assets_complete_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/assets/{asset_id}/parts/` | `api_v1_member_makerspaces_events_teams_assets_parts_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/assets/{asset_id}/resume/` | `api_v1_member_makerspaces_events_teams_assets_resume_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/cancel/` | `api_v1_member_makerspaces_events_teams_cancel_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/charges/` | `api_v1_member_makerspaces_events_teams_charges_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/charges/entry-fee/` | `api_v1_member_makerspaces_events_teams_charges_entry_fee_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/comments/` | `api_v1_member_makerspaces_events_teams_comments_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/comments/` | `api_v1_member_makerspaces_events_teams_comments_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/decline-request/` | `api_v1_member_makerspaces_events_teams_decline_request_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/gallery-consent/` | `api_v1_member_makerspaces_events_teams_gallery_consent_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/gallery-consent/grant/` | `api_v1_member_makerspaces_events_teams_gallery_consent_grant_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/gallery-consent/withdraw/` | `api_v1_member_makerspaces_events_teams_gallery_consent_withdraw_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/handover/` | `api_v1_member_makerspaces_events_teams_handover_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/invite/` | `api_v1_member_makerspaces_events_teams_invite_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/join-request/` | `api_v1_member_makerspaces_events_teams_join_request_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/leave/` | `api_v1_member_makerspaces_events_teams_leave_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/lock/` | `api_v1_member_makerspaces_events_teams_lock_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/remove-member/` | `api_v1_member_makerspaces_events_teams_remove_member_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/submission/` | `api_v1_member_makerspaces_events_teams_submission_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/submission/` | `api_v1_member_makerspaces_events_teams_submission_partial_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/submission/submit/` | `api_v1_member_makerspaces_events_teams_submission_submit_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/submission/withdraw/` | `api_v1_member_makerspaces_events_teams_submission_withdraw_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/guardian-consents` | `api_v1_member_makerspaces_guardian_consents_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guardian-consents` | `api_v1_member_makerspaces_guardian_consents_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guardian-consents/{profile_id}/leave` | `api_v1_member_makerspaces_guardian_consents_leave_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guardian-consents/{profile_id}/revoke` | `api_v1_member_makerspaces_guardian_consents_revoke_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guardian-consents/{profile_id}/sign` | `api_v1_member_makerspaces_guardian_consents_sign_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/guest-passes` | `api_v1_member_makerspaces_guest_passes_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/guest-passes/invitations` | `api_v1_member_makerspaces_guest_passes_invitations_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guest-passes/invitations/{invitation_id}/accept` | `api_v1_member_makerspaces_guest_passes_invitations_accept_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored` | `api_v1_member_makerspaces_guest_passes_sponsored_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored` | `api_v1_member_makerspaces_guest_passes_sponsored_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored/invitations` | `api_v1_member_makerspaces_guest_passes_sponsored_invitations_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored/invitations/withdraw` | `api_v1_member_makerspaces_guest_passes_sponsored_invitations_withdraw_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored/{pass_id}/revoke` | `api_v1_member_makerspaces_guest_passes_sponsored_revoke_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guest-passes/{pass_id}/accept-waiver` | `api_v1_member_makerspaces_guest_passes_accept_waiver_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/guest-passes/{pass_id}/wallet/{platform}` | `api_v1_member_makerspaces_guest_passes_wallet_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/incidents` | `api_v1_member_makerspaces_incidents_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/incidents` | `api_v1_member_makerspaces_incidents_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/join-prefill` | `api_v1_member_makerspaces_join_prefill_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/loans/{id}/renew` | `api_v1_member_makerspaces_loans_renew_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/lost-found` | `api_v1_member_makerspaces_lost_found_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/lost-found/{id}/claim-request` | `api_v1_member_makerspaces_lost_found_claim_request_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/machine-access` | `api_v1_member_makerspaces_machine_access_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/machine-types/{type_id}/guide` | `api_v1_member_makerspaces_machine_types_guide_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/machine-use/events/` | `api_v1_member_makerspaces_machine_use_events_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/machines` | `api_v1_member_makerspaces_machines_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/member-card` | `api_v1_member_makerspaces_member_card_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/member-card` | `api_v1_member_makerspaces_member_card_partial_update` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/member-card/photo` | `api_v1_member_makerspaces_member_card_photo_create` | ok | H |
| PUT | `/member/makerspaces/{makerspace_id}/member-card/photo` | `api_v1_member_makerspaces_member_card_photo_update` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/member-card/photo` | `api_v1_member_makerspaces_member_card_photo_destroy` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/member-card/photo/from-profile` | `api_v1_member_makerspaces_member_card_photo_from_profile_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/member-card/preview.pdf` | `api_v1_member_makerspaces_member_card_preview.pdf_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/membership-history` | `api_v1_member_makerspaces_membership_history_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/membership-pause` | `api_v1_member_makerspaces_membership_pause_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/membership-pause` | `api_v1_member_makerspaces_membership_pause_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/membership-pause` | `api_v1_member_makerspaces_membership_pause_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/my-groupings` | `api_v1_member_makerspaces_my_groupings_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/my-guardian-consent` | `api_v1_member_makerspaces_my_guardian_consent_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/my-usage` | `api_v1_member_makerspaces_my_usage_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/orders/` | `api_v1_member_makerspaces_orders_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/orders/{order_id}/` | `api_v1_member_makerspaces_orders_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/orders/{order_id}/attendees/` | `api_v1_member_makerspaces_orders_attendees_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/orders/{order_id}/cancel/` | `api_v1_member_makerspaces_orders_cancel_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/orders/{order_id}/chase/` | `api_v1_member_makerspaces_orders_chase_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/orders/{order_id}/seats/{seat_id}/claim/` | `api_v1_member_makerspaces_orders_seats_claim_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/orders/{order_id}/seats/{seat_id}/claim/` | `api_v1_member_makerspaces_orders_seats_claim_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/payment-documents` | `api_v1_member_makerspaces_payment_documents_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/payment-documents/{document_id}/download-url` | `api_v1_member_makerspaces_payment_documents_download_url_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/payments` | `api_v1_member_makerspaces_payments_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/payments/{payment_id}/checkout` | `api_v1_member_makerspaces_payments_checkout_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/payments/{payment_id}/mobile-intent` | `api_v1_member_makerspaces_payments_mobile_intent_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/payments/{payment_id}/paid-claim` | `api_v1_member_makerspaces_payments_paid_claim_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/payments/{payment_id}/refund-request` | `api_v1_member_makerspaces_payments_refund_request_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/payments/{payment_id}/refund-suggestion` | `api_v1_member_makerspaces_payments_refund_suggestion_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/pledges` | `api_v1_member_makerspaces_pledges_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/pledges/{id}` | `api_v1_member_makerspaces_pledges_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/prizes/` | `api_v1_member_makerspaces_prizes_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/profile` | `api_v1_member_makerspaces_profile_retrieve` | ok | H |
| PUT | `/member/makerspaces/{makerspace_id}/profile` | `api_v1_member_makerspaces_profile_update` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/profile` | `api_v1_member_makerspaces_profile_partial_update` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/profile/achievements` | `api_v1_member_makerspaces_profile_achievements_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/profile/achievements` | `api_v1_member_makerspaces_profile_achievements_create` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/profile/achievements/{id}` | `api_v1_member_makerspaces_profile_achievements_partial_update` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/profile/achievements/{id}` | `api_v1_member_makerspaces_profile_achievements_destroy` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/profile/handle` | `api_v1_member_makerspaces_profile_handle_create` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/profile/handle` | `api_v1_member_makerspaces_profile_handle_destroy` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/profile/image` | `api_v1_member_makerspaces_profile_image_create` | ok | H |
| PUT | `/member/makerspaces/{makerspace_id}/profile/image` | `api_v1_member_makerspaces_profile_image_update` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/profile/image` | `api_v1_member_makerspaces_profile_image_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/profile/project-import` | `api_v1_member_makerspaces_profile_project_import_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/profile/project-import` | `api_v1_member_makerspaces_profile_project_import_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/profile/timeline` | `api_v1_member_makerspaces_profile_timeline_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/profile/timeline` | `api_v1_member_makerspaces_profile_timeline_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/profile/timeline/{id}` | `api_v1_member_makerspaces_profile_timeline_retrieve` | ok | H |
| PATCH | `/member/makerspaces/{makerspace_id}/profile/timeline/{id}` | `api_v1_member_makerspaces_profile_timeline_partial_update` | ok | H |
| DELETE | `/member/makerspaces/{makerspace_id}/profile/timeline/{id}` | `api_v1_member_makerspaces_profile_timeline_destroy` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/projects` | `api_v1_member_makerspaces_projects_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/quizzes` | `api_v1_member_makerspaces_quizzes_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/quizzes/{id}` | `api_v1_member_makerspaces_quizzes_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/quizzes/{id}/attempts` | `api_v1_member_makerspaces_quizzes_attempts_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/quizzes/{id}/attempts` | `api_v1_member_makerspaces_quizzes_attempts_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/referrals` | `api_v1_member_makerspaces_referrals_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/refund-requests/{case_id}/withdraw` | `api_v1_member_makerspaces_refund_requests_withdraw_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/requests/{id}/withdraw` | `api_v1_member_makerspaces_requests_withdraw_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/skills` | `api_v1_member_makerspaces_skills_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/skills/suggestions` | `api_v1_member_makerspaces_skills_suggestions_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/space-notices` | `api_v1_member_makerspaces_space_notices_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/space-notices/{id}/dismiss` | `api_v1_member_makerspaces_space_notices_dismiss_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/space-notices/{id}/image` | `api_v1_member_makerspaces_space_notices_image_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/supervised-sessions` | `api_v1_member_makerspaces_supervised_sessions_retrieve` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/verification` | `api_v1_member_makerspaces_verification_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/verification` | `api_v1_member_makerspaces_verification_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/volunteer-credits` | `api_v1_member_makerspaces_volunteer_credits_list` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_member_makerspaces_volunteer_hours_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_member_makerspaces_volunteer_hours_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/waitlist` | `api_v1_member_makerspaces_waitlist_list` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/waitlist` | `api_v1_member_makerspaces_waitlist_create` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/waitlist/{id}/leave` | `api_v1_member_makerspaces_waitlist_leave_create` | ok | H |
| GET | `/member/makerspaces/{makerspace_id}/waiver` | `api_v1_member_makerspaces_waiver_retrieve` | ok | H |
| POST | `/member/makerspaces/{makerspace_id}/waiver/accept` | `api_v1_member_makerspaces_waiver_accept_create` | ok | H |
| GET | `/member/organizations/` | `api_v1_member_organizations_retrieve` | ok | H |
| GET | `/member/organizations/{id}/leave/` | `api_v1_member_organizations_leave_retrieve` | ok | H |
| POST | `/member/organizations/{id}/leave/` | `api_v1_member_organizations_leave_create` | ok | H S |
| GET | `/member/profile` | `api_v1_member_profile_retrieve` | ok | H |
| PUT | `/member/profile` | `api_v1_member_profile_update` | ok | H |
| PATCH | `/member/profile` | `api_v1_member_profile_partial_update` | ok | H |
| GET | `/member/profile-photo` | `api_v1_member_profile_photo_retrieve` | ok | - |
| POST | `/member/profile-photo` | `api_v1_member_profile_photo_create` | ok | - |
| PUT | `/member/profile-photo` | `api_v1_member_profile_photo_update` | ok | - |
| DELETE | `/member/profile-photo` | `api_v1_member_profile_photo_destroy` | ok | - |
| GET | `/member/profile-photo/content` | `api_v1_member_profile_photo_content_retrieve` | ok | - |
| GET | `/member/profile/achievements` | `api_v1_member_profile_achievements_list` | ok | H |
| POST | `/member/profile/achievements` | `api_v1_member_profile_achievements_create` | ok | H |
| PATCH | `/member/profile/achievements/{id}` | `api_v1_member_profile_achievements_partial_update` | ok | H |
| DELETE | `/member/profile/achievements/{id}` | `api_v1_member_profile_achievements_destroy` | ok | H |
| POST | `/member/profile/handle` | `api_v1_member_profile_handle_create` | ok | H |
| DELETE | `/member/profile/handle` | `api_v1_member_profile_handle_destroy` | ok | H |
| POST | `/member/profile/image` | `api_v1_member_profile_image_create` | ok | H |
| PUT | `/member/profile/image` | `api_v1_member_profile_image_update` | ok | H |
| DELETE | `/member/profile/image` | `api_v1_member_profile_image_destroy` | ok | H |
| GET | `/member/profile/project-import` | `api_v1_member_profile_project_import_list` | ok | H |
| POST | `/member/profile/project-import` | `api_v1_member_profile_project_import_create` | ok | H |
| GET | `/member/profile/timeline` | `api_v1_member_profile_timeline_list` | ok | H |
| POST | `/member/profile/timeline` | `api_v1_member_profile_timeline_create` | ok | H |
| GET | `/member/profile/timeline/{id}` | `api_v1_member_profile_timeline_retrieve` | ok | H |
| PATCH | `/member/profile/timeline/{id}` | `api_v1_member_profile_timeline_partial_update` | ok | H |
| DELETE | `/member/profile/timeline/{id}` | `api_v1_member_profile_timeline_destroy` | ok | H |
| GET | `/member/project-notices` | `api_v1_member_project_notices_retrieve` | ok | H |
| POST | `/member/project-notices` | `api_v1_member_project_notices_create` | ok | H |
| DELETE | `/member/project-notices/blocks/{owner_id}` | `api_v1_member_project_notices_blocks_destroy` | ok | H |
| POST | `/member/project-notices/invites/{id}` | `api_v1_member_project_notices_invites_create` | ok | H |
| DELETE | `/member/project-notices/invites/{id}` | `api_v1_member_project_notices_invites_destroy` | ok | H |
| GET | `/member/projects` | `api_v1_member_projects_list` | ok | H |
| POST | `/member/projects` | `api_v1_member_projects_create` | ok | H |
| GET | `/member/projects/teammate-search` | `api_v1_member_projects_teammate_search_retrieve` | ok | H |
| GET | `/member/projects/{id}` | `api_v1_member_projects_retrieve` | ok | H |
| PATCH | `/member/projects/{id}` | `api_v1_member_projects_partial_update` | ok | H |
| DELETE | `/member/projects/{id}` | `api_v1_member_projects_destroy` | ok | H |
| PUT | `/member/projects/{id}/banner` | `api_v1_member_projects_banner_update` | ok | H |
| DELETE | `/member/projects/{id}/banner` | `api_v1_member_projects_banner_destroy` | ok | H |
| POST | `/member/projects/{id}/gallery` | `api_v1_member_projects_gallery_create` | ok | H |
| DELETE | `/member/projects/{id}/gallery/{image_id}` | `api_v1_member_projects_gallery_destroy` | ok | H |
| GET | `/member/projects/{id}/invitations` | `api_v1_member_projects_invitations_list` | ok | H |
| DELETE | `/member/projects/{id}/invitations/{invite_id}` | `api_v1_member_projects_invitations_destroy` | ok | H |
| POST | `/member/projects/{id}/teammates` | `api_v1_member_projects_teammates_create` | ok | H |
| DELETE | `/member/projects/{id}/teammates/{user_id}` | `api_v1_member_projects_teammates_destroy` | ok | H |
| GET | `/member/saved-details/` | `api_v1_member_saved_details_retrieve` | ok | - |
| POST | `/member/saved-details/export/` | `api_v1_member_saved_details_export_create` | ok | - |
| GET | `/member/saved-details/export/{job_uuid}/` | `api_v1_member_saved_details_export_retrieve` | ok | - |
| GET | `/member/saved-details/export/{job_uuid}/download/` | `api_v1_member_saved_details_export_download_retrieve` | ok | - |
| POST | `/member/saved-details/prefill/` | `api_v1_member_saved_details_prefill_create` | ok | - |
| POST | `/member/saved-details/resume-assets/` | `api_v1_member_saved_details_resume_assets_create` | ok | - |
| GET | `/member/saved-details/resume-assets/{asset_id}/` | `api_v1_member_saved_details_resume_assets_retrieve` | ok | - |
| DELETE | `/member/saved-details/resume-assets/{asset_id}/` | `api_v1_member_saved_details_resume_assets_destroy` | ok | - |
| POST | `/member/saved-details/resume-assets/{asset_id}/complete/` | `api_v1_member_saved_details_resume_assets_complete_create` | ok | - |
| GET | `/member/saved-details/resume-assets/{asset_id}/download/` | `api_v1_member_saved_details_resume_assets_download_retrieve` | ok | - |
| GET | `/member/saved-details/save-intents/{operation_uuid}/` | `api_v1_member_saved_details_save_intents_retrieve` | ok | - |
| PUT | `/member/saved-details/{field_key}/` | `api_v1_member_saved_details_update` | ok | - |
| DELETE | `/member/saved-details/{field_key}/` | `api_v1_member_saved_details_destroy` | ok | - |
| GET | `/member/security-activity/` | `api_v1_member_security_activity_retrieve` | ok | - |
| GET | `/member/shop/orders/` | `api_v1_member_shop_orders_list` | ok | - |
| GET | `/member/shop/orders/{id}/` | `api_v1_member_shop_orders_retrieve` | ok | - |
| POST | `/member/shop/orders/{id}/cancel/` | `api_v1_member_shop_orders_cancel_create` | ok | - |
| GET | `/member/supervised-sessions/{id}` | `api_v1_member_supervised_sessions_retrieve` | ok | H |
| POST | `/member/supervised-sessions/{id}/close` | `api_v1_member_supervised_sessions_close_create` | ok | H |
| GET | `/member/supervised-sessions/{id}/people` | `api_v1_member_supervised_sessions_people_retrieve` | ok | H |
| POST | `/member/supervised-sessions/{id}/supervisees` | `api_v1_member_supervised_sessions_supervisees_create` | ok | H |
| DELETE | `/member/supervised-sessions/{id}/supervisees/{user_id}` | `api_v1_member_supervised_sessions_supervisees_destroy` | ok | H |
| POST | `/member/supervised-sessions/{id}/uses` | `api_v1_member_supervised_sessions_uses_create` | ok | H |
| POST | `/member/supervised-uses/{id}/end` | `api_v1_member_supervised_uses_end_create` | ok | H |
| GET | `/member/ticket-claims/{token}/` | `api_v1_member_ticket_claims_retrieve` | ok | - |
| POST | `/member/ticket-claims/{token}/` | `api_v1_member_ticket_claims_create` | ok | - |
| GET | `/member/ticket-transfers/{token}/` | `api_v1_member_ticket_transfers_retrieve` | ok | - |
| POST | `/member/ticket-transfers/{token}/` | `api_v1_member_ticket_transfers_create` | ok | - |
| GET | `/memberships/invitations` | `api_v1_memberships_invitations_retrieve` | ok | - |
| POST | `/memberships/invitations/{id}/claim` | `api_v1_memberships_invitations_claim_create` | ok | - |
| GET | `/memberships/me` | `api_v1_memberships_me_retrieve` | ok | - |
| PATCH | `/memberships/requests/{id}` | `api_v1_memberships_requests_partial_update` | ok | - |
| POST | `/memberships/{id}/accept-invitation` | `api_v1_memberships_accept_invitation_create` | ok | - |
| GET | `/notifications/announcements/{makerspace_id}` | `api_v1_notifications_announcements_retrieve` | ok | H |
| GET | `/notifications/browser-alerts/key` | `api_v1_notifications_browser_alerts_key_retrieve` | ok | - |
| GET | `/notifications/browser-alerts/{makerspace_id}` | `api_v1_notifications_browser_alerts_retrieve` | ok | H |
| POST | `/notifications/browser-alerts/{makerspace_id}` | `api_v1_notifications_browser_alerts_create` | ok | H |
| DELETE | `/notifications/browser-alerts/{makerspace_id}` | `api_v1_notifications_browser_alerts_destroy` | ok | H |
| POST | `/notifications/browser-firebase/may-resume` | `api_v1_notifications_browser_firebase_may_resume_create` | web-only | browser push; app: `POST /integrations/push/devices` |
| POST | `/notifications/browser-firebase/{makerspace_id}/challenge` | `api_v1_notifications_browser_firebase_challenge_create` | web-only | browser push; app: `POST /integrations/push/devices` |
| DELETE | `/notifications/browser-firebase/{makerspace_id}/challenge` | `api_v1_notifications_browser_firebase_challenge_destroy` | web-only | browser push; app: `POST /integrations/push/devices` |
| GET | `/notifications/browser-firebase/{makerspace_id}/config` | `api_v1_notifications_browser_firebase_config_retrieve` | web-only | browser push; app: `POST /integrations/push/devices` |
| POST | `/notifications/browser-firebase/{makerspace_id}/confirm` | `api_v1_notifications_browser_firebase_confirm_create` | web-only | browser push; app: `POST /integrations/push/devices` |
| POST | `/notifications/browser-firebase/{makerspace_id}/may-resume` | `api_v1_notifications_browser_firebase_space_may_resume_create` | web-only | browser push; app: `POST /integrations/push/devices` |
| GET | `/notifications/inbox/{makerspace_id}` | `api_v1_notifications_inbox_retrieve` | ok | H |
| GET | `/notifications/inbox/{makerspace_id}/families` | `api_v1_notifications_inbox_families_retrieve` | ok | H |
| POST | `/notifications/inbox/{makerspace_id}/read-all` | `api_v1_notifications_inbox_read_all_create` | ok | H |
| GET | `/notifications/inbox/{makerspace_id}/unread-count` | `api_v1_notifications_inbox_unread_count_retrieve` | ok | H |
| POST | `/notifications/inbox/{makerspace_id}/{id}/archive` | `api_v1_notifications_inbox_archive_create` | ok | H |
| POST | `/notifications/inbox/{makerspace_id}/{id}/read` | `api_v1_notifications_inbox_read_create` | ok | H |
| POST | `/notifications/inbox/{makerspace_id}/{id}/restore` | `api_v1_notifications_inbox_restore_create` | ok | H |
| POST | `/notifications/inbox/{makerspace_id}/{id}/snooze` | `api_v1_notifications_inbox_snooze_create` | ok | H |
| GET | `/notifications/preferences/{makerspace_id}` | `api_v1_notifications_preferences_retrieve` | ok | H |
| PATCH | `/notifications/preferences/{makerspace_id}` | `api_v1_notifications_preferences_partial_update` | ok | H |
| GET | `/notifications/unsubscribe/{token}` | `api_v1_notifications_unsubscribe_retrieve` | ok | - |
| POST | `/notifications/unsubscribe/{token}` | `api_v1_notifications_unsubscribe_create` | ok | - |
| GET | `/payment-documents/{document_id}/download` | `api_v1_payment_documents_download_retrieve` | ok | H |
| GET | `/platform-notices` | `api_v1_platform_notices_retrieve` | ok | - |
| GET | `/profiles/by-account/{user_id}/` | `api_v1_profiles_by_account_retrieve` | ok | - |
| GET | `/public/card-verifications/{token}` | `api_v1_public_card_verifications_retrieve` | ok | - |
| GET | `/public/donation-links/{token}` | `api_v1_public_donation_links_retrieve` | ok | - |
| POST | `/public/donation-links/{token}/checkout` | `api_v1_public_donation_links_checkout_create` | ok | - |
| POST | `/public/donation-links/{token}/claim` | `api_v1_public_donation_links_claim_create` | ok | - |
| GET | `/public/donation-links/{token}/tax-receipt.pdf` | `api_v1_public_donation_links_tax_receipt.pdf_retrieve` | ok | - |
| GET | `/public/event-certificates/{verification_id}/share.png` | `api_v1_public_event_certificates_share.png_retrieve` | ok | - |
| GET | `/public/event-certificates/{verification_id}/share/` | `api_v1_public_event_certificates_share_retrieve` | ok | - |
| GET | `/public/event-certificates/{verification_id}/verify/` | `api_v1_public_event_certificates_verify_retrieve` | ok | - |
| GET | `/public/event-codes/{code}/` | `api_v1_public_event_codes_by_code_retrieve` | ok | H |
| GET | `/public/event-codes/{public_token}/` | `api_v1_public_event_codes_by_token_retrieve` | ok | H |
| GET | `/public/event-programmes/{public_token}/context/` | `api_v1_public_event_programmes_context_retrieve` | ok | - |
| GET | `/public/event-programmes/{public_token}/crew/` | `api_v1_public_event_programmes_crew_list` | ok | - |
| GET | `/public/event-programmes/{public_token}/gallery/` | `api_v1_public_event_programmes_gallery_list` | ok | - |
| GET | `/public/event-programmes/{public_token}/gallery/assets/{public_asset_id}/` | `api_v1_public_event_programmes_gallery_assets_retrieve` | ok | - |
| GET | `/public/event-programmes/{public_token}/gallery/{entry_public_id}/` | `api_v1_public_event_programmes_gallery_retrieve` | ok | - |
| GET | `/public/event-programmes/{public_token}/member-cards/{card_public_id}/photo/` | `api_v1_public_event_programmes_member_cards_photo_retrieve` | ok | - |
| GET | `/public/event-programmes/{public_token}/peoples-choice/` | `api_v1_public_event_programmes_peoples_choice_retrieve` | ok | - |
| GET | `/public/event-programmes/{public_token}/prizes/` | `api_v1_public_event_programmes_prizes_list` | ok | - |
| GET | `/public/event-programmes/{public_token}/results/` | `api_v1_public_event_programmes_results_retrieve` | ok | - |
| GET | `/public/event-programmes/{public_token}/volunteer-postings/` | `api_v1_public_event_programmes_volunteer_postings_retrieve` | ok | - |
| POST | `/public/hosting/invitations/resolve` | `api_v1_public_hosting_invitations_resolve_create` | ok | - |
| POST | `/public/hosting/invitations/submit` | `api_v1_public_hosting_invitations_submit_create` | ok | - |
| POST | `/public/hosting/requests` | `api_v1_public_hosting_requests_create` | ok | - |
| POST | `/public/hosting/requests/open` | `api_v1_public_hosting_requests_open_create` | ok | - |
| POST | `/public/hosting/requests/resend-confirmation` | `api_v1_public_hosting_requests_resend_confirmation_create` | ok | - |
| POST | `/public/hosting/requests/resubmit` | `api_v1_public_hosting_requests_resubmit_create` | ok | - |
| GET | `/public/m/{makerspace_slug}/shop/` | `api_v1_public_m_shop_retrieve` | ok | H |
| POST | `/public/m/{makerspace_slug}/shop/email-code/` | `api_v1_public_m_shop_email_code_create` | ok | H |
| GET | `/public/m/{makerspace_slug}/shop/events/{public_token}/offers/` | `api_v1_public_m_shop_events_offers_retrieve` | ok | H |
| POST | `/public/m/{makerspace_slug}/shop/orders/` | `api_v1_public_m_shop_orders_create` | ok | H |
| GET | `/public/m/{makerspace_slug}/shop/orders/{token}/` | `api_v1_public_m_shop_orders_retrieve` | ok | H |
| POST | `/public/m/{makerspace_slug}/shop/orders/{token}/checkout/` | `api_v1_public_m_shop_orders_checkout_create` | ok | H |
| GET | `/public/m/{makerspace_slug}/shop/products/` | `api_v1_public_m_shop_products_list` | ok | H |
| GET | `/public/m/{makerspace_slug}/shop/products/{product_slug}/` | `api_v1_public_m_shop_products_retrieve` | ok | H |
| POST | `/public/m/{makerspace_slug}/shop/quote/` | `api_v1_public_m_shop_quote_create` | ok | H |
| GET | `/public/machine-service/3d-printer/requests/{public_token}/status` | `api_v1_public_machine_service_3d_printer_requests_status_retrieve` | ok | - |
| GET | `/public/machine-service/requests/{public_token}/status` | `api_v1_public_machine_service_requests_status_retrieve` | ok | - |
| GET | `/public/makerspaces/` | `api_v1_public_makerspaces_list` | ok | - |
| GET | `/public/makerspaces/{makerspace_slug}/availability` | `api_v1_public_makerspaces_availability_retrieve` | ok | H |
| GET | `/public/makerspaces/{makerspace_slug}/machines/now/` | `api_v1_public_makerspaces_machines_now_retrieve` | ok | H |
| GET | `/public/makerspaces/{makerspace_slug}/presence/here-now/` | `api_v1_public_makerspaces_presence_here_now_retrieve` | ok | H |
| GET | `/public/makerspaces/{makerspace_slug}/presence/now-config/` | `api_v1_public_makerspaces_presence_now_config_retrieve` | ok | H |
| GET | `/public/makerspaces/{makerspace_slug}/presence/now/` | `api_v1_public_makerspaces_presence_now_list` | ok | H |
| GET | `/public/organizations/` | `api_v1_public_organizations_list` | ok | - |
| GET | `/public/organizations/{slug}/` | `api_v1_public_organizations_retrieve` | ok | - |
| GET | `/public/organizations/{slug}/events/` | `api_v1_public_organizations_events_retrieve` | ok | - |
| GET | `/public/organizations/{slug}/id-programmes` | `api_v1_public_organizations_id_programmes_list` | ok | - |
| GET | `/public/organizations/{slug}/id-programmes/{programme_slug}` | `api_v1_public_organizations_id_programmes_retrieve` | ok | - |
| POST | `/public/organizations/{slug}/id-programmes/{programme_slug}/join` | `api_v1_public_organizations_id_programmes_join_create` | ok | - |
| POST | `/public/organizations/{slug}/id-programmes/{programme_slug}/join/photo` | `api_v1_public_organizations_id_programmes_join_photo_create` | ok | - |
| GET | `/public/organizations/{slug}/id-programmes/{programme_slug}/prefill` | `api_v1_public_organizations_id_programmes_prefill_retrieve` | ok | - |
| GET | `/public/organizations/{slug}/makerspaces/` | `api_v1_public_organizations_makerspaces_retrieve` | ok | - |
| GET | `/public/organizations/{slug}/page/` | `api_v1_public_organizations_page_retrieve` | ok | - |
| GET | `/public/organizations/{slug}/page/assets/{asset_id}/` | `api_v1_public_organizations_page_assets_retrieve` | ok | - |
| GET | `/public/page-handles/{handle}/` | `api_v1_public_page_handles_retrieve` | ok | H |
| GET | `/public/pay/{token}` | `api_v1_public_pay_retrieve` | ok | - |
| POST | `/public/pay/{token}/checkout` | `api_v1_public_pay_checkout_create` | ok | - |
| POST | `/public/pay/{token}/claim` | `api_v1_public_pay_claim_create` | ok | - |
| GET | `/public/pledge-links/{token}` | `api_v1_public_pledge_links_retrieve` | ok | - |
| POST | `/public/pledge-links/{token}` | `api_v1_public_pledge_links_create` | ok | - |
| GET | `/public/profiles/{handle}/` | `api_v1_public_profiles_retrieve` | ok | - |
| GET | `/public/profiles/{handle}/activity` | `api_v1_public_profiles_activity_retrieve` | ok | - |
| GET | `/public/profiles/{handle}/events` | `api_v1_public_profiles_events_retrieve` | ok | - |
| GET | `/public/profiles/{handle}/github` | `api_v1_public_profiles_github_retrieve` | ok | - |
| GET | `/public/profiles/{handle}/projects` | `api_v1_public_profiles_projects_retrieve` | ok | - |
| GET | `/public/requests/{public_token}/status` | `api_v1_public_requests_status_retrieve` | ok | - |
| GET | `/public/technician-opt-in/{token}` | `api_v1_public_technician_opt_in_retrieve` | ok | - |
| POST | `/public/technician-opt-in/{token}` | `api_v1_public_technician_opt_in_create` | ok | - |
| GET | `/public/{makerspace_slug}/bookings/calendar/{raw_token}.ics` | `api_v1_public_bookings_calendar_.ics_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/calendar/mine/{raw_token}.ics` | `api_v1_public_calendar_mine_.ics_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/calendar/shifts/{raw_token}.ics` | `api_v1_public_calendar_shifts_.ics_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/day-passes` | `api_v1_public_day_passes_list` | ok | H |
| GET | `/public/{makerspace_slug}/donations` | `api_v1_public_donations_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/donations/email-code` | `api_v1_public_donations_email_code_create` | ok | H |
| POST | `/public/{makerspace_slug}/donations/give` | `api_v1_public_donations_give_create` | ok | H |
| POST | `/public/{makerspace_slug}/donations/pledges` | `api_v1_public_donations_pledges_create` | ok | H |
| GET | `/public/{makerspace_slug}/equipment-kits/` | `api_v1_public_equipment_kits_list` | ok | H |
| GET | `/public/{makerspace_slug}/equipment-kits/{kit_id}/` | `api_v1_public_equipment_kit_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/event-calendar/{raw_token}.ics` | `api_v1_public_event_calendar_.ics_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events-calendar.ics` | `api_v1_public_events_calendar_by_makerspace_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/` | `api_v1_public_events_list` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/` | `api_v1_public_events_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/calendar.ics` | `api_v1_public_events_calendar_by_event_token_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/eligibility/` | `api_v1_public_events_eligibility_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/feedback/` | `api_v1_public_events_feedback_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/events/{public_token}/feedback/` | `api_v1_public_events_feedback_create` | ok | H |
| POST | `/public/{makerspace_slug}/events/{public_token}/register/` | `api_v1_public_events_register_create` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/share.png` | `api_v1_public_events_share.png_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/sponsors` | `api_v1_public_events_sponsors_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/tickets/` | `api_v1_public_events_tickets_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/events/{public_token}/tickets/` | `api_v1_public_events_tickets_create` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/venue/` | `api_v1_public_events_venue_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/website/` | `api_v1_public_events_website_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/website/assets/{asset_id}/` | `api_v1_public_events_website_assets_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/website/schedule/` | `api_v1_public_events_website_schedule_list` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/website/sections/{slug}/` | `api_v1_public_events_website_sections_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/website/sessions/{slug}/` | `api_v1_public_events_website_sessions_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/events/{public_token}/website/speakers/{slug}/` | `api_v1_public_events_website_speakers_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/inventory/` | `api_v1_public_inventory_list` | ok | H |
| GET | `/public/{makerspace_slug}/inventory/categories/` | `api_v1_public_inventory_categories_list` | ok | H |
| GET | `/public/{makerspace_slug}/inventory/{id}/` | `api_v1_public_inventory_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/inventory/{id}/watch/` | `api_v1_public_inventory_watch_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/inventory/{id}/watch/` | `api_v1_public_inventory_watch_create` | ok | H |
| DELETE | `/public/{makerspace_slug}/inventory/{id}/watch/` | `api_v1_public_inventory_watch_destroy` | ok | H |
| POST | `/public/{makerspace_slug}/invitation-requests` | `api_v1_public_invitation_requests_create` | ok | H |
| POST | `/public/{makerspace_slug}/issues` | `api_v1_public_issues_create` | ok | H |
| POST | `/public/{makerspace_slug}/issues/photos` | `api_v1_public_issues_photos_create` | ok | H |
| POST | `/public/{makerspace_slug}/machine-jobs` | `api_v1_public_machine_jobs_create` | ok | H |
| GET | `/public/{makerspace_slug}/machine-jobs/types` | `api_v1_public_machine_jobs_types_list` | ok | H |
| POST | `/public/{makerspace_slug}/machine-jobs/uploads` | `api_v1_public_machine_jobs_uploads_create` | ok | H |
| POST | `/public/{makerspace_slug}/machine-service-requests` | `api_v1_public_machine_service_requests_create` | ok | H |
| GET | `/public/{makerspace_slug}/machine-service/3d-printer/consumable-pools` | `api_v1_public_machine_service_3d_printer_consumable_pools_list` | ok | H |
| GET | `/public/{makerspace_slug}/machine-service/3d-printer/queues` | `api_v1_public_machine_service_3d_printer_queues_list` | ok | H |
| POST | `/public/{makerspace_slug}/machine-service/3d-printer/requests` | `api_v1_public_machine_service_3d_printer_requests_create` | ok | H |
| POST | `/public/{makerspace_slug}/machine-service/3d-printer/uploads` | `api_v1_public_machine_service_3d_printer_uploads_create` | ok | H |
| GET | `/public/{makerspace_slug}/machine-types/{type_id}/intake` | `api_v1_public_machine_types_intake_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/machines` | `api_v1_public_machines_list` | ok | H |
| GET | `/public/{makerspace_slug}/machines/details` | `api_v1_public_machines_details_list` | ok | H |
| GET | `/public/{makerspace_slug}/machines/{id}` | `api_v1_public_machines_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/member-units` | `api_v1_public_member_units_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/membership-admission` | `api_v1_public_membership_admission_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/membership-invites/{code}` | `api_v1_public_membership_invites_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/membership-plans` | `api_v1_public_membership_plans_list` | ok | H |
| GET | `/public/{makerspace_slug}/membership-plans/{plan_slug}` | `api_v1_public_membership_plans_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/membership-requests` | `api_v1_public_membership_requests_create` | ok | H |
| GET | `/public/{makerspace_slug}/my-bookings/` | `api_v1_public_my_bookings_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/my-bookings/calendar/` | `api_v1_public_my_bookings_calendar_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/my-bookings/calendar/` | `api_v1_public_my_bookings_calendar_create` | ok | H |
| DELETE | `/public/{makerspace_slug}/my-bookings/calendar/` | `api_v1_public_my_bookings_calendar_destroy` | ok | H |
| GET | `/public/{makerspace_slug}/my-bookings/{public_token}/calendar.ics` | `api_v1_public_my_bookings_calendar.ics_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/my-bookings/{public_token}/cancel/` | `api_v1_public_my_bookings_cancel_create` | ok | H |
| POST | `/public/{makerspace_slug}/my-bookings/{public_token}/checkout/` | `api_v1_public_my_bookings_checkout_create` | ok | H |
| GET | `/public/{makerspace_slug}/my-bookings/{public_token}/confirmation.png` | `api_v1_public_my_bookings_confirmation.png_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/my-bookings/{public_token}/confirmation/` | `api_v1_public_my_bookings_confirmation_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/my-bookings/{public_token}/pass.pdf` | `api_v1_public_my_bookings_pass.pdf_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/my-bookings/{public_token}/reschedule/` | `api_v1_public_my_bookings_reschedule_create` | ok | H |
| POST | `/public/{makerspace_slug}/my-bookings/{public_token}/rotate-checkin/` | `api_v1_public_my_bookings_rotate_checkin_create` | ok | H |
| GET | `/public/{makerspace_slug}/notices/` | `api_v1_public_notices_list` | ok | H |
| GET | `/public/{makerspace_slug}/notices/{id}/image/` | `api_v1_public_notices_image_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/page/` | `api_v1_public_page_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/page/assets/{asset_id}/` | `api_v1_public_page_assets_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/presence-sessions` | `api_v1_public_presence_sessions_create` | ok | H |
| GET | `/public/{makerspace_slug}/presence-sessions/current` | `api_v1_public_presence_sessions_current_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/presence-sessions/current/end` | `api_v1_public_presence_sessions_current_end_create` | ok | H |
| POST | `/public/{makerspace_slug}/presence-sessions/current/renew` | `api_v1_public_presence_sessions_current_renew_create` | ok | H |
| GET | `/public/{makerspace_slug}/presence-sessions/preferences` | `api_v1_public_presence_sessions_preferences_retrieve` | ok | H |
| PATCH | `/public/{makerspace_slug}/presence-sessions/preferences` | `api_v1_public_presence_sessions_preferences_partial_update` | ok | H |
| GET | `/public/{makerspace_slug}/presence-sessions/projects` | `api_v1_public_presence_sessions_projects_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/pricing/quote` | `api_v1_public_pricing_quote_create` | ok | H |
| POST | `/public/{makerspace_slug}/requests` | `api_v1_public_requests_create` | ok | H |
| POST | `/public/{makerspace_slug}/requests/contextual` | `api_v1_public_requests_contextual_create` | ok | H |
| POST | `/public/{makerspace_slug}/requests/email-code` | `api_v1_public_requests_email_code_create` | ok | H |
| GET | `/public/{makerspace_slug}/spaces/` | `api_v1_public_spaces_list` | ok | H |
| GET | `/public/{makerspace_slug}/spaces/{public_token}/` | `api_v1_public_spaces_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/spaces/{public_token}/availability/` | `api_v1_public_spaces_availability_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/spaces/{public_token}/book/` | `api_v1_public_spaces_book_create` | ok | H |
| GET | `/public/{makerspace_slug}/spaces/{public_token}/website/` | `api_v1_public_spaces_website_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/spaces/{public_token}/website/assets/{asset_id}/` | `api_v1_public_spaces_website_assets_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/sponsors` | `api_v1_public_sponsors_retrieve` | ok | H |
| GET | `/public/{makerspace_slug}/stats/` | `api_v1_public_stats_retrieve` | ok | H |
| POST | `/public/{makerspace_slug}/tools/checklist` | `api_v1_public_tools_checklist_create` | ok | H |
| POST | `/public/{makerspace_slug}/tools/checkout` | `api_v1_public_tools_checkout_create` | ok | H |
| POST | `/public/{makerspace_slug}/tools/evidence-url` | `api_v1_public_tools_evidence_url_create` | ok | H |
| POST | `/public/{makerspace_slug}/tools/return` | `api_v1_public_tools_return_create` | ok | H |
| GET | `/robots.txt` | `robots.txt_retrieve` | ok | - |
| GET | `/share/e/{code}/` | `share_e_by_code_retrieve` | ok | H |
| GET | `/share/e/{code}/cover/` | `share_e_cover_by_code_retrieve` | ok | H |
| GET | `/share/e/{public_token}/` | `share_e_by_token_retrieve` | ok | H |
| GET | `/share/e/{public_token}/cover/` | `share_e_cover_by_token_retrieve` | ok | H |
| GET | `/share/pages/{handle}/` | `share_pages_retrieve` | ok | H |
| GET | `/share/pages/{handle}/cover/` | `share_pages_cover_retrieve` | ok | H |
| GET | `/share/profiles/{handle}/` | `share_profiles_retrieve` | ok | - |
| GET | `/share/{kind}/{public_token}/` | `share_retrieve` | ok | - |
| GET | `/sitemap.xml` | `sitemap.xml_retrieve` | ok | - |
| GET | `/wallet/guest-pass/{token}.pkpass` | `api_v1_wallet_guest_pass_.pkpass_retrieve` | ok | - |

### Staff and space manager (1886)

| Method | Path | operationId | Status | Note |
|---|---|---|---|---|
| GET | `/admin/accessible-booking-spaces/` | `api_v1_admin_accessible_booking_spaces_retrieve` | ok | H? |
| GET | `/admin/accessible-events/` | `api_v1_admin_accessible_events_retrieve` | ok | H? |
| GET | `/admin/adapter-artifacts/{id}/url` | `api_v1_admin_adapter_artifacts_url_retrieve` | ok | H |
| GET | `/admin/adapter-bindings/{id}` | `api_v1_admin_adapter_bindings_retrieve` | ok | H |
| DELETE | `/admin/adapter-bindings/{id}` | `api_v1_admin_adapter_bindings_destroy` | ok | H |
| POST | `/admin/adapter-bindings/{id}/aim` | `api_v1_admin_adapter_bindings_aim_create` | ok | H |
| GET | `/admin/adapter-bindings/{id}/artifacts` | `api_v1_admin_adapter_bindings_artifacts_retrieve` | ok | H |
| POST | `/admin/adapter-bindings/{id}/commands` | `api_v1_admin_adapter_bindings_commands_create` | ok | H |
| PUT | `/admin/adapter-bindings/{id}/config` | `api_v1_admin_adapter_bindings_config_update` | ok | H |
| GET | `/admin/adapter-bindings/{id}/detections` | `api_v1_admin_adapter_bindings_detections_retrieve` | ok | H |
| POST | `/admin/adapter-bindings/{id}/indicate` | `api_v1_admin_adapter_bindings_indicate_create` | ok | H |
| GET | `/admin/adapter-bindings/{id}/jobs` | `api_v1_admin_adapter_bindings_jobs_retrieve` | ok | H |
| POST | `/admin/adapter-bindings/{id}/jobs` | `api_v1_admin_adapter_bindings_jobs_create` | ok | H |
| POST | `/admin/adapter-bindings/{id}/jog` | `api_v1_admin_adapter_bindings_jog_create` | ok | H |
| POST | `/admin/adapter-bindings/{id}/log-bundle` | `api_v1_admin_adapter_bindings_log_bundle_create` | ok | H |
| GET | `/admin/adapter-bindings/{id}/poses` | `api_v1_admin_adapter_bindings_poses_list` | ok | H |
| PUT | `/admin/adapter-bindings/{id}/poses` | `api_v1_admin_adapter_bindings_poses_update` | ok | H |
| DELETE | `/admin/adapter-bindings/{id}/poses` | `api_v1_admin_adapter_bindings_poses_destroy` | ok | H |
| GET | `/admin/adapter-bindings/{id}/position` | `api_v1_admin_adapter_bindings_position_retrieve` | ok | H |
| GET | `/admin/adapter-bindings/{id}/telemetry` | `api_v1_admin_adapter_bindings_telemetry_retrieve` | ok | H |
| POST | `/admin/adapter-bindings/{id}/watch` | `api_v1_admin_adapter_bindings_watch_create` | ok | H |
| DELETE | `/admin/adapter-credentials/{id}` | `api_v1_admin_adapter_credentials_destroy` | ok | H |
| DELETE | `/admin/adapter-watches/{id}` | `api_v1_admin_adapter_watches_destroy` | ok | H |
| POST | `/admin/adapter-watches/{id}/snapshot` | `api_v1_admin_adapter_watches_snapshot_create` | ok | H |
| GET | `/admin/adapters/{id}` | `api_v1_admin_adapters_retrieve` | ok | H |
| GET | `/admin/adapters/{id}/access-decisions` | `api_v1_admin_adapters_access_decisions_retrieve` | ok | H |
| POST | `/admin/adapters/{id}/bindings` | `api_v1_admin_adapters_bindings_create` | ok | H |
| GET | `/admin/adapters/{id}/commands` | `api_v1_admin_adapters_commands_list` | ok | H |
| GET | `/admin/adapters/{id}/config-versions` | `api_v1_admin_adapters_config_versions_list` | ok | H |
| POST | `/admin/adapters/{id}/config-versions` | `api_v1_admin_adapters_config_versions_create` | ok | H |
| GET | `/admin/adapters/{id}/events` | `api_v1_admin_adapters_events_list` | ok | H |
| GET | `/admin/adapters/{id}/usage` | `api_v1_admin_adapters_usage_retrieve` | ok | H |
| GET | `/admin/adapters/{id}/webhook` | `api_v1_admin_adapters_webhook_retrieve` | ok | H |
| PUT | `/admin/adapters/{id}/webhook` | `api_v1_admin_adapters_webhook_update` | ok | H |
| DELETE | `/admin/adapters/{id}/webhook` | `api_v1_admin_adapters_webhook_destroy` | ok | H |
| GET | `/admin/adapters/{id}/webhook/deliveries` | `api_v1_admin_adapters_webhook_deliveries_retrieve` | ok | H |
| POST | `/admin/adapters/{id}/webhook/rotate` | `api_v1_admin_adapters_webhook_rotate_create` | ok | H |
| GET | `/admin/api-clients/{id}` | `api_v1_admin_api_clients_retrieve` | ok | H |
| PATCH | `/admin/api-clients/{id}` | `api_v1_admin_api_clients_partial_update` | ok | H S |
| DELETE | `/admin/api-clients/{id}` | `api_v1_admin_api_clients_destroy` | ok | H S |
| POST | `/admin/api-clients/{id}/rotate-secret` | `api_v1_admin_api_clients_rotate_secret_create` | ok | H S |
| GET | `/admin/api-key-requests` | `api_v1_admin_api_key_requests_list` | ok | H? |
| POST | `/admin/api-key-requests` | `api_v1_admin_api_key_requests_create` | ok | H? S |
| PATCH | `/admin/assets/{id}` | `api_v1_admin_assets_partial_update` | ok | H |
| POST | `/admin/assets/{id}/fix-status` | `api_v1_admin_assets_fix_status_create` | ok | H |
| POST | `/admin/assets/{id}/qr` | `api_v1_admin_assets_qr_create` | ok | H |
| GET | `/admin/assets/{id}/qr-history` | `api_v1_admin_assets_qr_history_retrieve` | ok | H |
| POST | `/admin/assets/{id}/retire` | `api_v1_admin_assets_retire_create` | ok | H |
| GET | `/admin/assets/{id}/warranty` | `api_v1_admin_assets_warranty_retrieve` | ok | H |
| PUT | `/admin/assets/{id}/warranty` | `api_v1_admin_assets_warranty_update` | ok | H |
| GET | `/admin/audit-logs` | `api_v1_admin_audit_logs_list` | ok | H? |
| POST | `/admin/booking-issues/{id}/resolve/` | `api_v1_admin_booking_issues_resolve_create` | ok | H |
| PATCH | `/admin/booking-staff-grants/{id}/` | `api_v1_admin_booking_staff_grants_partial_update` | ok | H S |
| POST | `/admin/booking-staff-grants/{id}/revoke/` | `api_v1_admin_booking_staff_grants_revoke_create` | ok | H S |
| POST | `/admin/booking-staff-invites/{id}/revoke/` | `api_v1_admin_booking_staff_invites_revoke_create` | ok | H S |
| POST | `/admin/bookings/{id}/approve/` | `api_v1_admin_bookings_approve_create` | ok | H |
| POST | `/admin/bookings/{id}/cancel/` | `api_v1_admin_bookings_cancel_create` | ok | H |
| POST | `/admin/bookings/{id}/complete/` | `api_v1_admin_bookings_complete_create` | ok | H |
| PATCH | `/admin/bookings/{id}/details/` | `api_v1_admin_bookings_details_partial_update` | ok | H |
| POST | `/admin/bookings/{id}/no-show/` | `api_v1_admin_bookings_no_show_create` | ok | H |
| GET | `/admin/bookings/{id}/private-answers/` | `api_v1_admin_bookings_private_answers_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/bookings/{id}/readiness/` | `api_v1_admin_bookings_readiness_retrieve` | ok | H |
| POST | `/admin/bookings/{id}/reject/` | `api_v1_admin_bookings_reject_create` | ok | H |
| POST | `/admin/bookings/{id}/restore/` | `api_v1_admin_bookings_restore_create` | ok | H |
| POST | `/admin/bookings/{id}/time/` | `api_v1_admin_bookings_time_create` | ok | H |
| POST | `/admin/bulk/bookings/{decision}` | `api_v1_admin_bulk_bookings_create` | ok | H |
| POST | `/admin/bulk/event-registrations/{decision}` | `api_v1_admin_bulk_event_registrations_create` | ok | H |
| POST | `/admin/bulk/requests/{decision}` | `api_v1_admin_bulk_requests_create` | ok | H |
| GET | `/admin/card-designs/{id}` | `api_v1_admin_card_designs_retrieve` | ok | H |
| PUT | `/admin/card-designs/{id}` | `api_v1_admin_card_designs_update` | ok | H |
| DELETE | `/admin/card-designs/{id}` | `api_v1_admin_card_designs_destroy` | ok | H |
| POST | `/admin/card-designs/{id}/apply-template` | `api_v1_admin_card_designs_apply_template_create` | ok | H |
| POST | `/admin/card-designs/{id}/approve` | `api_v1_admin_card_designs_approve_create` | ok | H |
| POST | `/admin/card-designs/{id}/archive` | `api_v1_admin_card_designs_archive_create` | ok | H |
| GET | `/admin/card-designs/{id}/asset-library` | `api_v1_admin_card_designs_asset_library_list` | ok | H |
| DELETE | `/admin/card-designs/{id}/asset-library/{asset_id}` | `api_v1_admin_card_designs_asset_library_destroy` | ok | H |
| POST | `/admin/card-designs/{id}/assets` | `api_v1_admin_card_designs_assets_create` | ok | H |
| POST | `/admin/card-designs/{id}/assets/finalize` | `api_v1_admin_card_designs_assets_finalize_create` | ok | H |
| GET | `/admin/card-designs/{id}/assets/{asset_id}` | `api_v1_admin_card_designs_assets_retrieve` | ok | H |
| GET | `/admin/card-designs/{id}/badge-export` | `api_v1_admin_card_designs_badge_export_retrieve` | ok | H |
| POST | `/admin/card-designs/{id}/badge-import` | `api_v1_admin_card_designs_badge_import_create` | ok | H |
| POST | `/admin/card-designs/{id}/barcode` | `api_v1_admin_card_designs_barcode_create` | ok | H |
| GET | `/admin/card-designs/{id}/brand-kit` | `api_v1_admin_card_designs_brand_kit_retrieve` | ok | H |
| GET | `/admin/card-designs/{id}/calibration` | `api_v1_admin_card_designs_calibration_retrieve` | ok | H |
| POST | `/admin/card-designs/{id}/convert-to-free-canvas` | `api_v1_admin_card_designs_convert_to_free_canvas_create` | ok | H |
| POST | `/admin/card-designs/{id}/csv-merge` | `api_v1_admin_card_designs_csv_merge_create` | ok | H |
| GET | `/admin/card-designs/{id}/export` | `api_v1_admin_card_designs_export_retrieve` | ok | H |
| GET | `/admin/card-designs/{id}/fonts` | `api_v1_admin_card_designs_fonts_retrieve` | ok | H |
| POST | `/admin/card-designs/{id}/fonts/prepare` | `api_v1_admin_card_designs_fonts_prepare_create` | ok | H |
| GET | `/admin/card-designs/{id}/fonts/{family_slug}/{weight}` | `admin_card_design_font_file` | ok | H |
| GET | `/admin/card-designs/{id}/holders` | `api_v1_admin_card_designs_holders_list` | ok | H |
| GET | `/admin/card-designs/{id}/holders/{holder_id}` | `api_v1_admin_card_designs_holders_retrieve` | ok | H |
| POST | `/admin/card-designs/{id}/import` | `api_v1_admin_card_designs_import_create` | ok | H |
| POST | `/admin/card-designs/{id}/preview` | `api_v1_admin_card_designs_preview_create` | ok | H |
| POST | `/admin/card-designs/{id}/publish` | `api_v1_admin_card_designs_publish_create` | ok | H |
| POST | `/admin/card-designs/{id}/reject` | `api_v1_admin_card_designs_reject_create` | ok | H |
| POST | `/admin/card-designs/{id}/reset` | `api_v1_admin_card_designs_reset_create` | ok | H |
| GET | `/admin/card-designs/{id}/revisions` | `api_v1_admin_card_designs_revisions_list` | ok | H |
| GET | `/admin/card-designs/{id}/revisions/{revision}` | `api_v1_admin_card_designs_revisions_retrieve` | ok | H |
| POST | `/admin/card-designs/{id}/revisions/{revision}/restore` | `api_v1_admin_card_designs_revisions_restore_create` | ok | H |
| POST | `/admin/card-designs/{id}/submit` | `api_v1_admin_card_designs_submit_create` | ok | H |
| GET | `/admin/card-designs/{id}/templates` | `api_v1_admin_card_designs_templates_list` | ok | H |
| POST | `/admin/card-designs/{id}/unarchive` | `api_v1_admin_card_designs_unarchive_create` | ok | H |
| GET | `/admin/card-jobs/{id}` | `api_v1_admin_card_jobs_retrieve` | ok | H |
| POST | `/admin/card-jobs/{id}/cancel` | `api_v1_admin_card_jobs_cancel_create` | ok | H |
| GET | `/admin/card-jobs/{id}/result` | `api_v1_admin_card_jobs_result_retrieve` | ok | H |
| GET | `/admin/card-templates/{id}` | `api_v1_admin_card_templates_retrieve` | ok | H |
| PATCH | `/admin/card-templates/{id}` | `api_v1_admin_card_templates_partial_update` | ok | H |
| DELETE | `/admin/card-templates/{id}` | `api_v1_admin_card_templates_destroy` | ok | H |
| POST | `/admin/card-templates/{id}/duplicate` | `api_v1_admin_card_templates_duplicate_create` | ok | H |
| GET | `/admin/card-templates/{id}/export` | `api_v1_admin_card_templates_export_retrieve` | ok | H |
| GET | `/admin/card-verifications/{token}/staff` | `api_v1_admin_card_verifications_staff_retrieve` | ok | H |
| GET | `/admin/categories/{id}` | `api_v1_admin_categories_retrieve` | ok | H |
| PATCH | `/admin/categories/{id}` | `api_v1_admin_categories_partial_update` | ok | H |
| DELETE | `/admin/categories/{id}` | `api_v1_admin_categories_destroy` | ok | H |
| POST | `/admin/certification-grants/{id}/renew` | `api_v1_admin_certification_grants_renew_create` | ok | H |
| POST | `/admin/certification-grants/{id}/revoke` | `api_v1_admin_certification_grants_revoke_create` | ok | H |
| PATCH | `/admin/certification-types/{id}` | `api_v1_admin_certification_types_partial_update` | ok | H |
| DELETE | `/admin/certification-types/{id}` | `api_v1_admin_certification_types_destroy` | ok | H |
| GET | `/admin/certification-types/{id}/grants` | `api_v1_admin_certification_types_grants_retrieve` | ok | H |
| POST | `/admin/certification-types/{id}/grants` | `api_v1_admin_certification_types_grants_create` | ok | H |
| GET | `/admin/certification-types/{id}/members` | `api_v1_admin_certification_types_members_retrieve` | ok | H |
| GET | `/admin/containers/{id}` | `api_v1_admin_containers_retrieve` | ok | H |
| PATCH | `/admin/containers/{id}` | `api_v1_admin_containers_partial_update` | ok | H |
| GET | `/admin/containers/{id}/contents` | `api_v1_admin_containers_contents_retrieve` | ok | H |
| GET | `/admin/containers/{id}/history` | `api_v1_admin_containers_history_retrieve` | ok | H |
| POST | `/admin/containers/{id}/move` | `api_v1_admin_containers_move_create` | ok | H |
| PATCH | `/admin/device-printer-bindings/{id}` | `api_v1_admin_device_printer_bindings_partial_update` | ok | H |
| DELETE | `/admin/device-printer-bindings/{id}` | `api_v1_admin_device_printer_bindings_destroy` | ok | H |
| GET | `/admin/devices/{id}` | `api_v1_admin_devices_retrieve` | ok | H |
| PATCH | `/admin/devices/{id}` | `api_v1_admin_devices_partial_update` | ok | H |
| POST | `/admin/devices/{id}/enrollments` | `api_v1_admin_devices_enrollments_create` | ok | H |
| POST | `/admin/devices/{id}/revoke` | `api_v1_admin_devices_revoke_create` | ok | H |
| POST | `/admin/direct-loans/{id}/return` | `api_v1_admin_direct_loans_return_create` | ok | H |
| POST | `/admin/erasure-requests/{id}/approve` | `api_v1_admin_erasure_requests_approve_create` | ok | H |
| POST | `/admin/erasure-requests/{id}/reject` | `api_v1_admin_erasure_requests_reject_create` | ok | H |
| PATCH | `/admin/event-addons/{id}/` | `api_v1_admin_event_addons_partial_update` | ok | H |
| DELETE | `/admin/event-addons/{id}/` | `api_v1_admin_event_addons_destroy` | ok | H |
| GET | `/admin/event-certificates/{id}/download/` | `api_v1_admin_event_certificates_download_retrieve` | ok | H |
| POST | `/admin/event-certificates/{id}/reissue/` | `api_v1_admin_event_certificates_reissue_create` | ok | H |
| POST | `/admin/event-certificates/{id}/revoke/` | `api_v1_admin_event_certificates_revoke_create` | ok | H |
| POST | `/admin/event-collaborations/{id}/remove/` | `api_v1_admin_event_collaborations_remove_create` | ok | H |
| POST | `/admin/event-collaborations/{id}/respond/` | `api_v1_admin_event_collaborations_respond_create` | ok | H |
| PATCH | `/admin/event-id-cards/{id}` | `api_v1_admin_event_id_cards_partial_update` | ok | H |
| GET | `/admin/event-id-cards/{id}/download` | `api_v1_admin_event_id_cards_download_retrieve` | ok | H |
| POST | `/admin/event-id-cards/{id}/photo` | `api_v1_admin_event_id_cards_photo_create` | ok | H |
| PUT | `/admin/event-id-cards/{id}/photo` | `api_v1_admin_event_id_cards_photo_update` | ok | H |
| GET | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_retrieve` | ok | H |
| POST | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_create` | ok | H |
| PATCH | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_partial_update` | ok | H |
| DELETE | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_destroy` | ok | H |
| POST | `/admin/event-id-cards/{id}/reissue` | `api_v1_admin_event_id_cards_reissue_create` | ok | H |
| POST | `/admin/event-id-cards/{id}/revoke` | `api_v1_admin_event_id_cards_revoke_create` | ok | H |
| POST | `/admin/event-invites/{id}/revoke/` | `api_v1_admin_event_invites_revoke_create` | ok | H |
| GET | `/admin/event-orders/{id}/` | `api_v1_admin_event_orders_retrieve` | ok | H |
| POST | `/admin/event-orders/{id}/seats/{seat_id}/give-back/` | `api_v1_admin_event_orders_seats_give_back_create` | ok | H |
| GET | `/admin/event-partner-makerspaces/` | `api_v1_admin_event_partner_makerspaces_retrieve` | web-only | no makerspace to select: 403 |
| PATCH | `/admin/event-pass-types/{id}/` | `api_v1_admin_event_pass_types_partial_update` | ok | H |
| POST | `/admin/event-promos/{id}/revoke/` | `api_v1_admin_event_promos_revoke_create` | ok | H |
| GET | `/admin/event-registrations/{id}/answers/` | `api_v1_admin_event_registrations_answers_retrieve` | ok | H |
| PATCH | `/admin/event-registrations/{id}/answers/` | `api_v1_admin_event_registrations_answers_partial_update` | ok | H P |
| POST | `/admin/event-registrations/{id}/approve/` | `api_v1_admin_event_registrations_approve_create` | ok | H |
| POST | `/admin/event-registrations/{id}/cancel/` | `api_v1_admin_event_registrations_cancel_create` | ok | H |
| GET | `/admin/event-registrations/{id}/collect-payment/` | `api_v1_admin_event_registrations_collect_payment_retrieve` | ok | H |
| POST | `/admin/event-registrations/{id}/collect-payment/` | `api_v1_admin_event_registrations_collect_payment_create` | ok | H |
| POST | `/admin/event-registrations/{id}/correct-attendance/` | `api_v1_admin_event_registrations_correct_attendance_create` | ok | H |
| POST | `/admin/event-registrations/{id}/mark-attended/` | `api_v1_admin_event_registrations_mark_attended_create` | ok | H |
| POST | `/admin/event-registrations/{id}/pay-link/` | `api_v1_admin_event_registrations_pay_link_create` | ok | H |
| GET | `/admin/event-registrations/{id}/private-answers/` | `api_v1_admin_event_registrations_private_answers_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/event-registrations/{id}/promote/` | `api_v1_admin_event_registrations_promote_create` | ok | H |
| POST | `/admin/event-registrations/{id}/reject/` | `api_v1_admin_event_registrations_reject_create` | ok | H |
| POST | `/admin/event-registrations/{id}/requote/` | `api_v1_admin_event_registrations_requote_create` | ok | H |
| POST | `/admin/event-registrations/{id}/restore/` | `api_v1_admin_event_registrations_restore_create` | ok | H |
| POST | `/admin/event-series-collaborations/{id}/remove/` | `api_v1_admin_event_series_collaborations_remove_create` | ok | H |
| POST | `/admin/event-series-collaborations/{id}/respond/` | `api_v1_admin_event_series_collaborations_respond_create` | ok | H |
| POST | `/admin/event-series-invites/{id}/revoke/` | `api_v1_admin_event_series_invites_revoke_create` | ok | H |
| GET | `/admin/event-series/{id}/` | `api_v1_admin_event_series_retrieve` | ok | H |
| PATCH | `/admin/event-series/{id}/` | `api_v1_admin_event_series_partial_update` | ok | H |
| POST | `/admin/event-series/{id}/cancel/` | `api_v1_admin_event_series_cancel_create` | ok | H |
| GET | `/admin/event-series/{id}/collaborators/` | `api_v1_admin_event_series_collaborators_list` | ok | H |
| PUT | `/admin/event-series/{id}/collaborators/` | `api_v1_admin_event_series_collaborators_update` | ok | H |
| POST | `/admin/event-series/{id}/complete/` | `api_v1_admin_event_series_complete_create` | ok | H |
| POST | `/admin/event-series/{id}/extend/` | `api_v1_admin_event_series_extend_create` | ok | H |
| GET | `/admin/event-series/{id}/guests/` | `api_v1_admin_event_series_guests_retrieve` | ok | H |
| POST | `/admin/event-series/{id}/image` | `api_v1_admin_event_series_image_create` | ok | H |
| PUT | `/admin/event-series/{id}/image` | `api_v1_admin_event_series_image_update` | ok | H |
| DELETE | `/admin/event-series/{id}/image` | `api_v1_admin_event_series_image_destroy` | ok | H |
| GET | `/admin/event-series/{id}/invites/` | `api_v1_admin_event_series_invites_retrieve` | ok | H |
| POST | `/admin/event-series/{id}/invites/` | `api_v1_admin_event_series_invites_create` | ok | H |
| GET | `/admin/event-series/{id}/occurrences/` | `api_v1_admin_event_series_occurrences_retrieve` | ok | H |
| GET | `/admin/event-series/{id}/pass-types/` | `api_v1_admin_event_series_pass_types_retrieve` | ok | H |
| POST | `/admin/event-series/{id}/pass-types/` | `api_v1_admin_event_series_pass_types_create` | ok | H |
| POST | `/admin/event-series/{id}/publish/` | `api_v1_admin_event_series_publish_create` | ok | H |
| GET | `/admin/event-series/{id}/staff-grants/` | `api_v1_admin_event_series_staff_grants_retrieve` | ok | H |
| GET | `/admin/event-series/{id}/staff-invites/` | `api_v1_admin_event_series_staff_invites_retrieve` | ok | H |
| POST | `/admin/event-series/{id}/staff-invites/` | `api_v1_admin_event_series_staff_invites_create` | ok | H S |
| GET | `/admin/event-series/{id}/website/` | `api_v1_admin_event_series_website_retrieve` | ok | H |
| PUT | `/admin/event-series/{id}/website/` | `api_v1_admin_event_series_website_update` | ok | H |
| POST | `/admin/event-series/{id}/website/assets/` | `api_v1_admin_event_series_website_assets_create` | ok | H |
| GET | `/admin/event-series/{id}/website/assets/{asset_id}` | `api_v1_admin_event_series_website_assets_retrieve` | ok | H |
| DELETE | `/admin/event-series/{id}/website/assets/{asset_id}` | `api_v1_admin_event_series_website_assets_destroy` | ok | H |
| POST | `/admin/event-series/{id}/website/release/` | `api_v1_admin_event_series_website_release_create` | ok | H |
| POST | `/admin/event-series/{id}/website/sessions/{slug}/delay/` | `api_v1_admin_event_series_website_sessions_delay_create` | ok | H |
| POST | `/admin/event-speakers/{id}/remove/` | `api_v1_admin_event_speakers_remove_create` | ok | H |
| PATCH | `/admin/event-staff-grants/{id}/` | `api_v1_admin_event_staff_grants_partial_update` | ok | H S |
| POST | `/admin/event-staff-grants/{id}/revoke/` | `api_v1_admin_event_staff_grants_revoke_create` | ok | H S |
| POST | `/admin/event-staff-invites/{id}/revoke/` | `api_v1_admin_event_staff_invites_revoke_create` | ok | H S |
| PATCH | `/admin/event-ticket-types/{id}/` | `api_v1_admin_event_ticket_types_partial_update` | ok | H |
| DELETE | `/admin/event-ticket-types/{id}/` | `api_v1_admin_event_ticket_types_destroy` | ok | H |
| GET | `/admin/events/host-options/` | `api_v1_admin_events_host_options_list` | ok | H |
| GET | `/admin/events/insights/` | `api_v1_admin_events_insights_retrieve` | ok | H? |
| GET | `/admin/events/{id}/` | `api_v1_admin_events_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/` | `api_v1_admin_events_partial_update` | ok | H |
| DELETE | `/admin/events/{id}/` | `api_v1_admin_events_destroy` | ok | H |
| GET | `/admin/events/{id}/addons/` | `api_v1_admin_events_addons_retrieve` | ok | H |
| POST | `/admin/events/{id}/addons/` | `api_v1_admin_events_addons_create` | ok | H |
| GET | `/admin/events/{id}/analytics/extras/` | `api_v1_admin_events_analytics_extras_retrieve` | ok | H |
| POST | `/admin/events/{id}/application-decisions/cancel/` | `api_v1_admin_events_application_decisions_cancel_create` | ok | H |
| POST | `/admin/events/{id}/application-decisions/preview/` | `api_v1_admin_events_application_decisions_preview_create` | ok | H |
| POST | `/admin/events/{id}/application-decisions/release/` | `api_v1_admin_events_application_decisions_release_create` | ok | H |
| POST | `/admin/events/{id}/application-decisions/stage/` | `api_v1_admin_events_application_decisions_stage_create` | ok | H |
| GET | `/admin/events/{id}/application-decisions/{batch_id}/` | `api_v1_admin_events_application_decisions_retrieve` | ok | H |
| POST | `/admin/events/{id}/application-review/assign/` | `api_v1_admin_events_application_review_assign_create` | ok | H |
| GET | `/admin/events/{id}/application-reviews/{review_id}/` | `api_v1_admin_events_application_reviews_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/application-reviews/{review_id}/` | `api_v1_admin_events_application_reviews_partial_update` | ok | H |
| GET | `/admin/events/{id}/application-stages/` | `api_v1_admin_events_application_stages_list` | ok | H |
| POST | `/admin/events/{id}/application-stages/` | `api_v1_admin_events_application_stages_create` | ok | H |
| PATCH | `/admin/events/{id}/application-stages/{stage_id}/` | `api_v1_admin_events_application_stages_partial_update` | ok | H |
| POST | `/admin/events/{id}/application-stages/{stage_id}/assignment-apply/` | `api_v1_admin_events_application_stages_assignment_apply_create` | ok | H |
| POST | `/admin/events/{id}/application-stages/{stage_id}/assignment-preview/` | `api_v1_admin_events_application_stages_assignment_preview_create` | ok | H |
| GET | `/admin/events/{id}/application-stages/{stage_id}/my-reviews/` | `api_v1_admin_events_application_stages_my_reviews_retrieve` | ok | H |
| POST | `/admin/events/{id}/application-stages/{stage_id}/my-reviews/{assignment_id}/` | `api_v1_admin_events_application_stages_my_reviews_create` | ok | H |
| PUT | `/admin/events/{id}/application-stages/{stage_id}/panel/` | `api_v1_admin_events_application_stages_panel_update` | ok | H |
| GET | `/admin/events/{id}/application-stages/{stage_id}/progress/` | `api_v1_admin_events_application_stages_progress_list` | ok | H |
| GET | `/admin/events/{id}/applications/` | `api_v1_admin_events_applications_retrieve` | ok | H |
| POST | `/admin/events/{id}/applications/{application_id}/extend-rsvp/` | `api_v1_admin_events_applications_extend_rsvp_create` | ok | H |
| POST | `/admin/events/{id}/applications/{application_id}/rsvp-on-behalf/` | `api_v1_admin_events_applications_rsvp_on_behalf_create` | ok | H |
| GET | `/admin/events/{id}/assets/{asset_id}/download/` | `api_v1_admin_events_assets_download_retrieve` | ok | H |
| GET | `/admin/events/{id}/assets/{asset_id}/preview/` | `api_v1_admin_events_assets_preview_retrieve` | ok | H |
| GET | `/admin/events/{id}/assigned-sponsors/` | `api_v1_admin_events_assigned_sponsors_retrieve` | ok | H |
| GET | `/admin/events/{id}/attendance-confirmation/` | `api_v1_admin_events_attendance_confirmation_retrieve` | ok | H |
| POST | `/admin/events/{id}/attendance-confirmation/` | `api_v1_admin_events_attendance_confirmation_create` | ok | H |
| PUT | `/admin/events/{id}/audience-organizations/` | `api_v1_admin_events_audience_organizations_update` | ok | H |
| GET | `/admin/events/{id}/badge-designs` | `api_v1_admin_events_badge_designs_retrieve` | ok | H |
| POST | `/admin/events/{id}/badge-designs/{role}` | `api_v1_admin_events_badge_designs_create` | ok | H |
| GET | `/admin/events/{id}/badge-template/` | `api_v1_admin_events_badge_template_retrieve` | ok | H |
| PUT | `/admin/events/{id}/badge-template/` | `api_v1_admin_events_badge_template_update` | ok | H |
| POST | `/admin/events/{id}/badges.pdf` | `api_v1_admin_events_badges.pdf_create` | ok | H |
| POST | `/admin/events/{id}/badges/design-preview.pdf` | `api_v1_admin_events_badges_design_preview.pdf_create` | ok | H |
| GET | `/admin/events/{id}/badges/designs/` | `api_v1_admin_events_badges_designs_retrieve` | ok | H |
| POST | `/admin/events/{id}/badges/designs/` | `api_v1_admin_events_badges_designs_create` | ok | H |
| GET | `/admin/events/{id}/badges/desk` | `api_v1_admin_events_badges_desk_retrieve` | ok | H |
| POST | `/admin/events/{id}/badges/desk` | `api_v1_admin_events_badges_desk_create` | ok | H |
| GET | `/admin/events/{id}/badges/desk-design/` | `api_v1_admin_events_badges_desk_design_retrieve` | ok | H |
| POST | `/admin/events/{id}/badges/print-jobs/` | `api_v1_admin_events_badges_print_jobs_create` | ok | H |
| GET | `/admin/events/{id}/badges/print-jobs/{job_id}/` | `api_v1_admin_events_badges_print_jobs_retrieve` | ok | H |
| GET | `/admin/events/{id}/badges/print-jobs/{job_id}/download/` | `api_v1_admin_events_badges_print_jobs_download_retrieve` | ok | H |
| POST | `/admin/events/{id}/badges/print-receipts` | `api_v1_admin_events_badges_print_receipts_create` | ok | H |
| GET | `/admin/events/{id}/broadcast-templates/` | `api_v1_admin_events_broadcast_templates_list` | ok | H |
| GET | `/admin/events/{id}/broadcasts/` | `api_v1_admin_events_broadcasts_list` | ok | H |
| POST | `/admin/events/{id}/broadcasts/` | `api_v1_admin_events_broadcasts_create` | ok | H |
| GET | `/admin/events/{id}/broadcasts/{campaign_id}/` | `api_v1_admin_events_broadcasts_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/broadcasts/{campaign_id}/` | `api_v1_admin_events_broadcasts_partial_update` | ok | H |
| DELETE | `/admin/events/{id}/broadcasts/{campaign_id}/` | `api_v1_admin_events_broadcasts_destroy` | ok | H |
| POST | `/admin/events/{id}/broadcasts/{campaign_id}/cancel/` | `api_v1_admin_events_broadcasts_cancel_create` | ok | H |
| POST | `/admin/events/{id}/broadcasts/{campaign_id}/preview/` | `api_v1_admin_events_broadcasts_preview_create` | ok | H |
| POST | `/admin/events/{id}/broadcasts/{campaign_id}/queue/` | `api_v1_admin_events_broadcasts_queue_create` | ok | H |
| POST | `/admin/events/{id}/broadcasts/{campaign_id}/schedule/` | `api_v1_admin_events_broadcasts_schedule_create` | ok | H |
| POST | `/admin/events/{id}/broadcasts/{campaign_id}/send/` | `api_v1_admin_events_broadcasts_send_create` | ok | H |
| GET | `/admin/events/{id}/broadcasts/{campaign_id}/tallies/` | `api_v1_admin_events_broadcasts_tallies_retrieve` | ok | H |
| POST | `/admin/events/{id}/broadcasts/{campaign_id}/test/` | `api_v1_admin_events_broadcasts_test_create` | ok | H |
| POST | `/admin/events/{id}/cancel/` | `api_v1_admin_events_cancel_create` | ok | H |
| GET | `/admin/events/{id}/card-designs` | `api_v1_admin_events_card_designs_retrieve` | ok | H |
| GET | `/admin/events/{id}/card-jobs` | `api_v1_admin_events_card_jobs_list` | ok | H |
| POST | `/admin/events/{id}/card-jobs` | `api_v1_admin_events_card_jobs_create` | ok | H |
| POST | `/admin/events/{id}/card-jobs/preview` | `api_v1_admin_events_card_jobs_preview_create` | ok | H |
| GET | `/admin/events/{id}/card-settings` | `api_v1_admin_events_card_settings_retrieve` | ok | H |
| PUT | `/admin/events/{id}/card-settings` | `api_v1_admin_events_card_settings_update` | ok | H |
| POST | `/admin/events/{id}/certificate-artwork/` | `api_v1_admin_events_certificate_artwork_create` | ok | H |
| GET | `/admin/events/{id}/certificate-artwork/by-resource/{resource_id}/` | `api_v1_admin_events_certificate_artwork_by_resource_retrieve` | ok | H |
| GET | `/admin/events/{id}/certificate-artwork/{artwork_id}/` | `api_v1_admin_events_certificate_artwork_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificate-artwork/{artwork_id}/finalize/` | `api_v1_admin_events_certificate_artwork_finalize_create` | ok | H |
| GET | `/admin/events/{id}/certificate-template/` | `api_v1_admin_events_certificate_template_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificate-template/` | `api_v1_admin_events_certificate_template_create` | ok | H |
| PUT | `/admin/events/{id}/certificate-template/` | `api_v1_admin_events_certificate_template_update` | ok | H |
| POST | `/admin/events/{id}/certificate-template/preview.pdf` | `api_v1_admin_events_certificate_template_preview.pdf_create` | ok | H |
| GET | `/admin/events/{id}/certificates/batches/{batch_id}/` | `api_v1_admin_events_certificates_batches_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificates/bulk/` | `api_v1_admin_events_certificates_bulk_create` | ok | H |
| GET | `/admin/events/{id}/certificates/eligibility/` | `api_v1_admin_events_certificates_eligibility_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificates/issue-plan/` | `api_v1_admin_events_certificates_issue_plan_create` | ok | H |
| POST | `/admin/events/{id}/certificates/issue-plan/sample.pdf` | `api_v1_admin_events_certificates_issue_plan_sample.pdf_create` | ok | H |
| POST | `/admin/events/{id}/certificates/issue-plan/values/` | `api_v1_admin_events_certificates_issue_plan_values_create` | ok | H |
| GET | `/admin/events/{id}/certificates/issued/` | `api_v1_admin_events_certificates_issued_retrieve` | ok | H |
| GET | `/admin/events/{id}/certificates/signatories/` | `api_v1_admin_events_certificates_signatories_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificates/signatories/` | `api_v1_admin_events_certificates_signatories_create` | ok | H |
| GET | `/admin/events/{id}/certificates/signatories/approval-policy/` | `api_v1_admin_events_certificates_signatories_approval_policy_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificates/signatories/approval-policy/` | `api_v1_admin_events_certificates_signatories_approval_policy_create` | ok | H |
| GET | `/admin/events/{id}/certificates/signatories/candidates/` | `api_v1_admin_events_certificates_signatories_candidates_list` | ok | H |
| DELETE | `/admin/events/{id}/certificates/signatories/{slot}/` | `api_v1_admin_events_certificates_signatories_destroy` | ok | H |
| GET | `/admin/events/{id}/certificates/verification-policy/` | `api_v1_admin_events_certificates_verification_policy_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificates/verification-policy/` | `api_v1_admin_events_certificates_verification_policy_create` | ok | H |
| GET | `/admin/events/{id}/certificates/{certificate_id}/png/` | `api_v1_admin_events_certificates_png_retrieve` | ok | H |
| POST | `/admin/events/{id}/certificates/{certificate_id}/reissue/` | `api_v1_admin_events_certificates_reissue_create` | ok | H |
| POST | `/admin/events/{id}/certificates/{certificate_id}/revoke/` | `api_v1_admin_events_certificates_revoke_create` | ok | H |
| POST | `/admin/events/{id}/check-in/card-scan` | `api_v1_admin_events_check_in_card_scan_create` | ok | H |
| GET | `/admin/events/{id}/check-in/offline-roster/` | `api_v1_admin_events_check_in_offline_roster_retrieve` | ok | H |
| POST | `/admin/events/{id}/check-in/offline-sync/` | `api_v1_admin_events_check_in_offline_sync_create` | ok | H |
| POST | `/admin/events/{id}/check-in/resolve/` | `api_v1_admin_events_check_in_resolve_create` | ok | H |
| GET | `/admin/events/{id}/check-in/station/` | `api_v1_admin_events_check_in_station_retrieve` | ok | H |
| DELETE | `/admin/events/{id}/check-in/station/` | `api_v1_admin_events_check_in_station_destroy` | ok | H |
| POST | `/admin/events/{id}/check-in/station/reveal/` | `api_v1_admin_events_check_in_station_reveal_create` | ok | H |
| POST | `/admin/events/{id}/check-in/station/rotate/` | `api_v1_admin_events_check_in_station_rotate_create` | ok | H |
| GET | `/admin/events/{id}/check-ins/` | `api_v1_admin_events_check_ins_retrieve` | ok | H |
| GET | `/admin/events/{id}/checkin-lists/` | `api_v1_admin_events_checkin_lists_list` | ok | H |
| POST | `/admin/events/{id}/checkin-lists/` | `api_v1_admin_events_checkin_lists_create` | ok | H |
| POST | `/admin/events/{id}/checkin-lists/reorder/` | `api_v1_admin_events_checkin_lists_reorder_create` | ok | H |
| PATCH | `/admin/events/{id}/checkin-lists/{list_id}/` | `api_v1_admin_events_checkin_lists_partial_update` | ok | H |
| GET | `/admin/events/{id}/checkin-lists/{list_id}/lookup/` | `api_v1_admin_events_checkin_lists_lookup_retrieve` | ok | H |
| POST | `/admin/events/{id}/checkin-lists/{list_id}/scan/` | `api_v1_admin_events_checkin_lists_scan_create` | ok | H |
| POST | `/admin/events/{id}/checkin-lists/{list_id}/scan/{scan_id}/undo/` | `api_v1_admin_events_checkin_lists_scan_undo_create` | ok | H |
| GET | `/admin/events/{id}/collaborators/` | `api_v1_admin_events_collaborators_list` | ok | H |
| PUT | `/admin/events/{id}/collaborators/` | `api_v1_admin_events_collaborators_update` | ok | H |
| POST | `/admin/events/{id}/complete/` | `api_v1_admin_events_complete_create` | ok | H |
| GET | `/admin/events/{id}/crew/` | `api_v1_admin_events_crew_list` | ok | H |
| POST | `/admin/events/{id}/crew/` | `api_v1_admin_events_crew_create` | ok | H |
| GET | `/admin/events/{id}/crew/catering/` | `api_v1_admin_events_crew_catering_retrieve` | ok | H |
| POST | `/admin/events/{id}/crew/reorder/` | `api_v1_admin_events_crew_reorder_create` | ok | H |
| PATCH | `/admin/events/{id}/crew/{crew_id}/` | `api_v1_admin_events_crew_partial_update` | ok | H |
| POST | `/admin/events/{id}/crew/{crew_id}/decide/` | `api_v1_admin_events_crew_decide_create` | ok | H |
| POST | `/admin/events/{id}/crew/{crew_id}/remove/` | `api_v1_admin_events_crew_remove_create` | ok | H |
| GET | `/admin/events/{id}/deposits/` | `api_v1_admin_events_deposits_retrieve` | ok | H |
| POST | `/admin/events/{id}/deposits/settle/` | `api_v1_admin_events_deposits_settle_create` | ok | H |
| GET | `/admin/events/{id}/design-seeds/` | `api_v1_admin_events_design_seeds_retrieve` | ok | H |
| POST | `/admin/events/{id}/design-seeds/install/` | `api_v1_admin_events_design_seeds_install_create` | ok | H |
| POST | `/admin/events/{id}/design-seeds/preview.pdf` | `api_v1_admin_events_design_seeds_preview.pdf_create` | ok | H |
| POST | `/admin/events/{id}/duplicate/` | `api_v1_admin_events_duplicate_create` | ok | H |
| GET | `/admin/events/{id}/eligible-members/` | `api_v1_admin_events_eligible_members_list` | ok | H |
| GET | `/admin/events/{id}/feedback-responses/` | `api_v1_admin_events_feedback_responses_retrieve` | ok | H |
| GET | `/admin/events/{id}/feedback-survey/` | `api_v1_admin_events_feedback_survey_retrieve` | ok | H |
| PUT | `/admin/events/{id}/feedback-survey/` | `api_v1_admin_events_feedback_survey_update` | ok | H |
| POST | `/admin/events/{id}/feedback-survey/close/` | `api_v1_admin_events_feedback_survey_close_create` | ok | H |
| POST | `/admin/events/{id}/feedback-survey/open/` | `api_v1_admin_events_feedback_survey_open_create` | ok | H |
| POST | `/admin/events/{id}/feedback-survey/templates/` | `api_v1_admin_events_feedback_survey_templates_create` | ok | H |
| GET | `/admin/events/{id}/finalists/` | `api_v1_admin_events_finalists_retrieve` | ok | H |
| POST | `/admin/events/{id}/finalists/apply/` | `api_v1_admin_events_finalists_apply_create` | ok | H |
| GET | `/admin/events/{id}/finalists/preview/` | `api_v1_admin_events_finalists_preview_retrieve` | ok | H |
| POST | `/admin/events/{id}/finalists/publish/` | `api_v1_admin_events_finalists_publish_create` | ok | H |
| GET | `/admin/events/{id}/forms/{form_key}/` | `api_v1_admin_events_forms_retrieve` | ok | H |
| PUT | `/admin/events/{id}/forms/{form_key}/` | `api_v1_admin_events_forms_update` | ok | H |
| POST | `/admin/events/{id}/forms/{form_key}/validate/` | `api_v1_admin_events_forms_validate_create` | ok | H |
| GET | `/admin/events/{id}/gallery/` | `api_v1_admin_events_gallery_retrieve` | ok | H |
| POST | `/admin/events/{id}/gallery/amend/` | `api_v1_admin_events_gallery_amend_create` | ok | H |
| POST | `/admin/events/{id}/gallery/correct-result/` | `api_v1_admin_events_gallery_correct_result_create` | ok | H |
| POST | `/admin/events/{id}/gallery/entries/{entry_id}/hide/` | `api_v1_admin_events_gallery_entries_hide_create` | ok | H |
| POST | `/admin/events/{id}/gallery/publish/` | `api_v1_admin_events_gallery_publish_create` | ok | H |
| GET | `/admin/events/{id}/guest-passes/` | `api_v1_admin_events_guest_passes_retrieve` | ok | H |
| GET | `/admin/events/{id}/hackathon/` | `api_v1_admin_events_hackathon_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/hackathon/` | `api_v1_admin_events_hackathon_partial_update` | ok | H |
| GET | `/admin/events/{id}/hackathon/mlh-presets/` | `api_v1_admin_events_hackathon_mlh_presets_list` | ok | H |
| GET | `/admin/events/{id}/help-teams/` | `api_v1_admin_events_help_teams_retrieve` | ok | H |
| GET | `/admin/events/{id}/help-types/` | `api_v1_admin_events_help_types_list` | ok | H |
| POST | `/admin/events/{id}/help-types/` | `api_v1_admin_events_help_types_create` | ok | H |
| GET | `/admin/events/{id}/help-types/{type_id}/` | `api_v1_admin_events_help_types_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/help-types/{type_id}/` | `api_v1_admin_events_help_types_partial_update` | ok | H |
| GET | `/admin/events/{id}/help/` | `api_v1_admin_events_help_list` | ok | H |
| POST | `/admin/events/{id}/help/` | `api_v1_admin_events_help_create` | ok | H |
| GET | `/admin/events/{id}/help/{help_id}/` | `api_v1_admin_events_help_retrieve` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/assign/` | `api_v1_admin_events_help_assign_create` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/claim/` | `api_v1_admin_events_help_claim_create` | ok | H |
| GET | `/admin/events/{id}/help/{help_id}/comments/` | `api_v1_admin_events_help_comments_retrieve` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/comments/` | `api_v1_admin_events_help_comments_create` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/release/` | `api_v1_admin_events_help_release_create` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/renew/` | `api_v1_admin_events_help_renew_create` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/reopen/` | `api_v1_admin_events_help_reopen_create` | ok | H |
| POST | `/admin/events/{id}/help/{help_id}/resolve/` | `api_v1_admin_events_help_resolve_create` | ok | H |
| GET | `/admin/events/{id}/id-cards` | `api_v1_admin_events_id_cards_list` | ok | H |
| POST | `/admin/events/{id}/id-cards` | `api_v1_admin_events_id_cards_create` | ok | H |
| GET | `/admin/events/{id}/id-cards/extras` | `api_v1_admin_events_id_cards_extras_list` | ok | H |
| POST | `/admin/events/{id}/image` | `api_v1_admin_events_image_create` | ok | H |
| PUT | `/admin/events/{id}/image` | `api_v1_admin_events_image_update` | ok | H |
| DELETE | `/admin/events/{id}/image` | `api_v1_admin_events_image_destroy` | ok | H |
| GET | `/admin/events/{id}/invites/` | `api_v1_admin_events_invites_retrieve` | ok | H |
| POST | `/admin/events/{id}/invites/` | `api_v1_admin_events_invites_create` | ok | H |
| POST | `/admin/events/{id}/invites/bulk/` | `api_v1_admin_events_invites_bulk_create` | ok | H |
| GET | `/admin/events/{id}/judge-assignments/` | `api_v1_admin_events_judge_assignments_list` | ok | H |
| GET | `/admin/events/{id}/judge-assignments/{assignment_id}/` | `api_v1_admin_events_judge_assignments_retrieve` | ok | H |
| POST | `/admin/events/{id}/judge-assignments/{assignment_id}/rank/` | `api_v1_admin_events_judge_assignments_rank_create` | ok | H |
| POST | `/admin/events/{id}/judge-assignments/{assignment_id}/recuse/` | `api_v1_admin_events_judge_assignments_recuse_create` | ok | H |
| POST | `/admin/events/{id}/judge-assignments/{assignment_id}/score/` | `api_v1_admin_events_judge_assignments_score_create` | ok | H |
| POST | `/admin/events/{id}/judge-assignments/{assignment_id}/skip/` | `api_v1_admin_events_judge_assignments_skip_create` | ok | H |
| GET | `/admin/events/{id}/judging-rounds/` | `api_v1_admin_events_judging_rounds_list` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/` | `api_v1_admin_events_judging_rounds_create` | ok | H |
| GET | `/admin/events/{id}/judging-rounds/{round_id}/` | `api_v1_admin_events_judging_rounds_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/judging-rounds/{round_id}/` | `api_v1_admin_events_judging_rounds_partial_update` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/assign/` | `api_v1_admin_events_judging_rounds_assign_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/close/` | `api_v1_admin_events_judging_rounds_close_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/finalize/` | `api_v1_admin_events_judging_rounds_finalize_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/next-project/` | `api_v1_admin_events_judging_rounds_next_project_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/open/` | `api_v1_admin_events_judging_rounds_open_create` | ok | H |
| GET | `/admin/events/{id}/judging-rounds/{round_id}/pairwise/` | `api_v1_admin_events_judging_rounds_pairwise_retrieve` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/pairwise/compare/` | `api_v1_admin_events_judging_rounds_pairwise_compare_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/pairwise/next/` | `api_v1_admin_events_judging_rounds_pairwise_next_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/pairwise/recuse/` | `api_v1_admin_events_judging_rounds_pairwise_recuse_create` | ok | H |
| POST | `/admin/events/{id}/judging-rounds/{round_id}/pairwise/skip/` | `api_v1_admin_events_judging_rounds_pairwise_skip_create` | ok | H |
| GET | `/admin/events/{id}/judging-rounds/{round_id}/pairwise/standings/` | `api_v1_admin_events_judging_rounds_pairwise_standings_retrieve` | ok | H |
| GET | `/admin/events/{id}/judging-rounds/{round_id}/progress/` | `api_v1_admin_events_judging_rounds_progress_retrieve` | ok | H |
| GET | `/admin/events/{id}/judging-signals/` | `api_v1_admin_events_judging_signals_retrieve` | ok | H |
| GET | `/admin/events/{id}/judging/scores-export/` | `api_v1_admin_events_judging_scores_export_retrieve` | ok | H |
| GET | `/admin/events/{id}/lists/{list_key}/` | `api_v1_admin_events_lists_retrieve` | ok | H |
| GET | `/admin/events/{id}/lists/{list_key}/export/` | `api_v1_admin_events_lists_export_retrieve` | ok | H |
| GET | `/admin/events/{id}/lists/{list_key}/presets/` | `api_v1_admin_events_lists_presets_retrieve` | ok | H |
| GET | `/admin/events/{id}/loans/` | `api_v1_admin_events_loans_retrieve` | ok | H |
| GET | `/admin/events/{id}/mentor-alert-routes/` | `api_v1_admin_events_mentor_alert_routes_retrieve` | ok | H |
| PUT | `/admin/events/{id}/mentor-alert-routes/` | `api_v1_admin_events_mentor_alert_routes_update` | ok | H |
| GET | `/admin/events/{id}/mentor-analytics/` | `api_v1_admin_events_mentor_analytics_retrieve` | ok | H |
| GET | `/admin/events/{id}/mentor-assignments/` | `api_v1_admin_events_mentor_assignments_retrieve` | ok | H |
| POST | `/admin/events/{id}/mentor-assignments/` | `api_v1_admin_events_mentor_assignments_create` | ok | H |
| POST | `/admin/events/{id}/mentor-assignments/assign/` | `api_v1_admin_events_mentor_assignments_assign_create` | ok | H |
| POST | `/admin/events/{id}/mentor-assignments/preview/` | `api_v1_admin_events_mentor_assignments_preview_create` | ok | H |
| POST | `/admin/events/{id}/mentor-assignments/{assignment_id}/activate/` | `api_v1_admin_events_mentor_assignments_activate_create` | ok | H |
| POST | `/admin/events/{id}/mentor-assignments/{assignment_id}/end/` | `api_v1_admin_events_mentor_assignments_end_create` | ok | H |
| POST | `/admin/events/{id}/mentor-attention/mute/` | `api_v1_admin_events_mentor_attention_mute_create` | ok | H |
| GET | `/admin/events/{id}/mentor-conflicts/` | `api_v1_admin_events_mentor_conflicts_retrieve` | ok | H |
| POST | `/admin/events/{id}/mentor-conflicts/` | `api_v1_admin_events_mentor_conflicts_create` | ok | H |
| GET | `/admin/events/{id}/mentor-profiles/{assignment_id}/` | `api_v1_admin_events_mentor_profiles_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/mentor-profiles/{assignment_id}/` | `api_v1_admin_events_mentor_profiles_partial_update` | ok | H |
| GET | `/admin/events/{id}/mentor-rounds/` | `api_v1_admin_events_mentor_rounds_list` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/` | `api_v1_admin_events_mentor_rounds_create` | ok | H |
| GET | `/admin/events/{id}/mentor-rounds/{round_id}/` | `api_v1_admin_events_mentor_rounds_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/mentor-rounds/{round_id}/` | `api_v1_admin_events_mentor_rounds_partial_update` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/close/` | `api_v1_admin_events_mentor_rounds_close_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/nominations/` | `api_v1_admin_events_mentor_rounds_nominations_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/open/` | `api_v1_admin_events_mentor_rounds_open_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/skip/` | `api_v1_admin_events_mentor_rounds_skip_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/teams/{team_id}/claim/` | `api_v1_admin_events_mentor_rounds_teams_claim_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/teams/{team_id}/heartbeat/` | `api_v1_admin_events_mentor_rounds_teams_heartbeat_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/teams/{team_id}/release/` | `api_v1_admin_events_mentor_rounds_teams_release_create` | ok | H |
| POST | `/admin/events/{id}/mentor-rounds/{round_id}/teams/{team_id}/submit/` | `api_v1_admin_events_mentor_rounds_teams_submit_create` | ok | H |
| GET | `/admin/events/{id}/orders/` | `api_v1_admin_events_orders_retrieve` | ok | H |
| PUT | `/admin/events/{id}/organizers/` | `api_v1_admin_events_organizers_update` | ok | H |
| GET | `/admin/events/{id}/pairwise-rounds/` | `api_v1_admin_events_pairwise_rounds_retrieve` | ok | H |
| GET | `/admin/events/{id}/participation-settings/` | `api_v1_admin_events_participation_settings_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/participation-settings/` | `api_v1_admin_events_participation_settings_partial_update` | ok | H |
| GET | `/admin/events/{id}/peoples-choice/` | `api_v1_admin_events_peoples_choice_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/peoples-choice/` | `api_v1_admin_events_peoples_choice_partial_update` | ok | H |
| GET | `/admin/events/{id}/peoples-choice/payouts/` | `api_v1_admin_events_peoples_choice_payouts_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/peoples-choice/payouts/` | `api_v1_admin_events_peoples_choice_payouts_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/peoples-choice/publish/` | `api_v1_admin_events_peoples_choice_publish_create` | ok | H |
| GET | `/admin/events/{id}/peoples-choice/standings/` | `api_v1_admin_events_peoples_choice_standings_retrieve` | ok | H |
| GET | `/admin/events/{id}/peoples-choice/votes/` | `api_v1_admin_events_peoples_choice_votes_retrieve` | ok | H |
| POST | `/admin/events/{id}/peoples-choice/votes/{handle}/void/` | `api_v1_admin_events_peoples_choice_votes_void_create` | ok | H |
| POST | `/admin/events/{id}/prize-awards/{award_id}/forfeit/` | `api_v1_admin_events_prize_awards_forfeit_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-awards/{award_id}/fulfil/` | `api_v1_admin_events_prize_awards_fulfil_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-awards/{award_id}/split/` | `api_v1_admin_events_prize_awards_split_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/events/{id}/prize-claims/` | `api_v1_admin_events_prize_claims_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/events/{id}/prize-outcomes/` | `api_v1_admin_events_prize_outcomes_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-outcomes/{outcome_id}/resolve/` | `api_v1_admin_events_prize_outcomes_resolve_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/events/{id}/prize-payouts/` | `api_v1_admin_events_prize_payouts_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-payouts/` | `api_v1_admin_events_prize_payouts_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-payouts/{payout_id}/reverse/` | `api_v1_admin_events_prize_payouts_reverse_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/events/{id}/prize-pool/` | `api_v1_admin_events_prize_pool_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-shares/{share_id}/reveal/` | `api_v1_admin_events_prize_shares_reveal_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/events/{id}/prize-shares/{share_id}/verify/` | `api_v1_admin_events_prize_shares_verify_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/events/{id}/prizes/` | `api_v1_admin_events_prizes_list` | ok | H |
| POST | `/admin/events/{id}/prizes/` | `api_v1_admin_events_prizes_create` | ok | H |
| GET | `/admin/events/{id}/prizes/{prize_id}/` | `api_v1_admin_events_prizes_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/prizes/{prize_id}/` | `api_v1_admin_events_prizes_partial_update` | ok | H |
| GET | `/admin/events/{id}/programme-options/` | `api_v1_admin_events_programme_options_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/programme-options/` | `api_v1_admin_events_programme_options_partial_update` | ok | H |
| GET | `/admin/events/{id}/programme/live/` | `api_v1_admin_events_programme_live_retrieve` | ok | H |
| GET | `/admin/events/{id}/programme/publishing/` | `api_v1_admin_events_programme_publishing_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/programme/publishing/` | `api_v1_admin_events_programme_publishing_partial_update` | ok | H |
| GET | `/admin/events/{id}/programme/readiness/` | `api_v1_admin_events_programme_readiness_retrieve` | ok | H |
| GET | `/admin/events/{id}/promo-codes/` | `api_v1_admin_events_promo_codes_retrieve` | ok | H |
| POST | `/admin/events/{id}/promo-codes/` | `api_v1_admin_events_promo_codes_create` | ok | H |
| POST | `/admin/events/{id}/publish/` | `api_v1_admin_events_publish_create` | ok | H |
| GET | `/admin/events/{id}/refund-policy/` | `api_v1_admin_events_refund_policy_retrieve` | ok | H |
| POST | `/admin/events/{id}/refund-policy/` | `api_v1_admin_events_refund_policy_create` | ok | H |
| GET | `/admin/events/{id}/registrations/` | `api_v1_admin_events_registrations_retrieve` | ok | H |
| POST | `/admin/events/{id}/registrations/` | `api_v1_admin_events_registrations_create` | ok | H |
| POST | `/admin/events/{id}/registrations/{registration_id}/credential/revoke/` | `api_v1_admin_events_registrations_credential_revoke_create` | ok | H |
| POST | `/admin/events/{id}/registrations/{registration_id}/credential/rotate/` | `api_v1_admin_events_registrations_credential_rotate_create` | ok | H |
| POST | `/admin/events/{id}/registrations/{registration_id}/reaccept/` | `api_v1_admin_events_registrations_reaccept_create` | ok | H |
| GET | `/admin/events/{id}/reimbursements/claims/` | `api_v1_admin_events_reimbursements_claims_list` | ok | H |
| GET | `/admin/events/{id}/reimbursements/claims/{claim_id}/` | `api_v1_admin_events_reimbursements_claims_retrieve` | ok | H |
| POST | `/admin/events/{id}/reimbursements/claims/{claim_id}/attendance-attestations/` | `api_v1_admin_events_reimbursements_claims_attendance_attestations_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/claims/{claim_id}/correct-decision/` | `api_v1_admin_events_reimbursements_claims_correct_decision_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/claims/{claim_id}/extend/` | `api_v1_admin_events_reimbursements_claims_extend_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/claims/{claim_id}/receipt-allocation-overrides/` | `api_v1_admin_events_reimbursements_claims_receipt_allocation_overrides_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/claims/{claim_id}/review/` | `api_v1_admin_events_reimbursements_claims_review_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/crew-pool/` | `api_v1_admin_events_reimbursements_crew_pool_create` | ok | H S? |
| GET | `/admin/events/{id}/reimbursements/programme/` | `api_v1_admin_events_reimbursements_programme_retrieve` | ok | H |
| POST | `/admin/events/{id}/reimbursements/programme/` | `api_v1_admin_events_reimbursements_programme_create` | ok | H S? |
| PATCH | `/admin/events/{id}/reimbursements/programme/` | `api_v1_admin_events_reimbursements_programme_partial_update` | ok | H S? |
| GET | `/admin/events/{id}/reimbursements/requests/` | `api_v1_admin_events_reimbursements_requests_retrieve` | ok | H |
| POST | `/admin/events/{id}/reimbursements/requests/{request_id}/decide/` | `api_v1_admin_events_reimbursements_requests_decide_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/requests/{request_id}/direct-booking/` | `api_v1_admin_events_reimbursements_requests_direct_booking_create` | ok | H S? |
| POST | `/admin/events/{id}/reimbursements/requests/{request_id}/direct-booking/cancel/` | `api_v1_admin_events_reimbursements_requests_direct_booking_cancel_create` | ok | H S? |
| GET | `/admin/events/{id}/reimbursements/staff-claims/` | `api_v1_admin_events_reimbursements_staff_claims_retrieve` | ok | H |
| POST | `/admin/events/{id}/reimbursements/staff-claims/` | `api_v1_admin_events_reimbursements_staff_claims_create` | ok | H S? |
| GET | `/admin/events/{id}/results/correct/` | `api_v1_admin_events_results_correct_retrieve` | ok | H |
| POST | `/admin/events/{id}/results/correct/` | `api_v1_admin_events_results_correct_create` | ok | H |
| GET | `/admin/events/{id}/results/finalize/` | `api_v1_admin_events_results_finalize_retrieve` | ok | H |
| POST | `/admin/events/{id}/results/finalize/` | `api_v1_admin_events_results_finalize_create` | ok | H |
| GET | `/admin/events/{id}/results/preview/` | `api_v1_admin_events_results_preview_retrieve` | ok | H |
| POST | `/admin/events/{id}/results/preview/` | `api_v1_admin_events_results_preview_create` | ok | H |
| GET | `/admin/events/{id}/results/publish/` | `api_v1_admin_events_results_publish_retrieve` | ok | H |
| POST | `/admin/events/{id}/results/publish/` | `api_v1_admin_events_results_publish_create` | ok | H |
| POST | `/admin/events/{id}/results/send-email/` | `api_v1_admin_events_results_send_email_create` | ok | H |
| POST | `/admin/events/{id}/results/unpublish/` | `api_v1_admin_events_results_unpublish_create` | ok | H |
| GET | `/admin/events/{id}/roles/` | `api_v1_admin_events_roles_list` | ok | H |
| POST | `/admin/events/{id}/roles/` | `api_v1_admin_events_roles_create` | ok | H |
| GET | `/admin/events/{id}/roles/{assignment_id}/` | `api_v1_admin_events_roles_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/roles/{assignment_id}/` | `api_v1_admin_events_roles_partial_update` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/admit/` | `api_v1_admin_events_roles_admit_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/approve/` | `api_v1_admin_events_roles_approve_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/complete/` | `api_v1_admin_events_roles_complete_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/reconfirm/` | `api_v1_admin_events_roles_reconfirm_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/reject/` | `api_v1_admin_events_roles_reject_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/reopen-answers/` | `api_v1_admin_events_roles_reopen_answers_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/requirement-completions/` | `api_v1_admin_events_roles_requirement_completions_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/requirement-overrides/` | `api_v1_admin_events_roles_requirement_overrides_create` | ok | H |
| POST | `/admin/events/{id}/roles/{assignment_id}/revoke/` | `api_v1_admin_events_roles_revoke_create` | ok | H |
| GET | `/admin/events/{id}/sales-settings/` | `api_v1_admin_events_sales_settings_retrieve` | ok | H |
| PUT | `/admin/events/{id}/sales-settings/` | `api_v1_admin_events_sales_settings_update` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/adjust-hours/` | `api_v1_admin_events_shift_signups_adjust_hours_create` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/approve/` | `api_v1_admin_events_shift_signups_approve_create` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/check-in/` | `api_v1_admin_events_shift_signups_check_in_create` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/check-out/` | `api_v1_admin_events_shift_signups_check_out_create` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/no-show/` | `api_v1_admin_events_shift_signups_no_show_create` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/verify-hours/` | `api_v1_admin_events_shift_signups_verify_hours_create` | ok | H |
| POST | `/admin/events/{id}/shift-signups/{signup_id}/withdraw/` | `api_v1_admin_events_shift_signups_withdraw_create` | ok | H |
| GET | `/admin/events/{id}/shifts/` | `api_v1_admin_events_shifts_list` | ok | H |
| POST | `/admin/events/{id}/shifts/` | `api_v1_admin_events_shifts_create` | ok | H |
| GET | `/admin/events/{id}/shifts/{shift_id}/` | `api_v1_admin_events_shifts_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/shifts/{shift_id}/` | `api_v1_admin_events_shifts_partial_update` | ok | H |
| GET | `/admin/events/{id}/short-link/` | `api_v1_admin_events_short_link_retrieve` | ok | H |
| POST | `/admin/events/{id}/short-link/` | `api_v1_admin_events_short_link_create` | ok | H |
| POST | `/admin/events/{id}/short-link/regenerate/` | `api_v1_admin_events_short_link_regenerate_create` | ok | H |
| GET | `/admin/events/{id}/speaker-candidates/` | `api_v1_admin_events_speaker_candidates_retrieve` | ok | H |
| GET | `/admin/events/{id}/speakers/` | `api_v1_admin_events_speakers_retrieve` | ok | H |
| POST | `/admin/events/{id}/speakers/` | `api_v1_admin_events_speakers_create` | ok | H |
| POST | `/admin/events/{id}/speakers/invite/` | `api_v1_admin_events_speakers_invite_create` | ok | H |
| GET | `/admin/events/{id}/sponsors/` | `adminEventSponsorsList` | web-only | no makerspace to select: 403 |
| POST | `/admin/events/{id}/sponsors/` | `adminEventSponsorCreate` | web-only | no makerspace to select: 403 |
| GET | `/admin/events/{id}/sponsors/{sponsor_id}/` | `adminEventSponsorGet` | web-only | no makerspace to select: 403 |
| PATCH | `/admin/events/{id}/sponsors/{sponsor_id}/` | `adminEventSponsorUpdate` | web-only | no makerspace to select: 403 |
| DELETE | `/admin/events/{id}/sponsors/{sponsor_id}/` | `adminEventSponsorDelete` | web-only | no makerspace to select: 403 |
| POST | `/admin/events/{id}/sponsors/{sponsor_id}/prizes/{prize_id}/propose/` | `api_v1_admin_events_sponsors_prizes_propose_create` | ok | H |
| GET | `/admin/events/{id}/sponsors/{sponsor_id}/resumes/{participant_asset_id}/` | `api_v1_admin_events_sponsors_resumes_retrieve` | ok | H |
| GET | `/admin/events/{id}/sponsors/{sponsor_id}/submissions/` | `api_v1_admin_events_sponsors_submissions_retrieve` | ok | H |
| GET | `/admin/events/{id}/staff-grants/` | `api_v1_admin_events_staff_grants_retrieve` | ok | H |
| GET | `/admin/events/{id}/staff-invites/` | `api_v1_admin_events_staff_invites_retrieve` | ok | H |
| POST | `/admin/events/{id}/staff-invites/` | `api_v1_admin_events_staff_invites_create` | ok | H S |
| GET | `/admin/events/{id}/stage-assignments/` | `api_v1_admin_events_stage_assignments_retrieve` | ok | H |
| POST | `/admin/events/{id}/stage-assignments/{assignment_id}/cancel/` | `api_v1_admin_events_stage_assignments_cancel_create` | ok | H S? |
| POST | `/admin/events/{id}/stage-assignments/{assignment_id}/extend/` | `api_v1_admin_events_stage_assignments_extend_create` | ok | H S? |
| POST | `/admin/events/{id}/stage-assignments/{assignment_id}/reassign/` | `api_v1_admin_events_stage_assignments_reassign_create` | ok | H S? |
| POST | `/admin/events/{id}/stage-assignments/{assignment_id}/reopen/` | `api_v1_admin_events_stage_assignments_reopen_create` | ok | H S? |
| GET | `/admin/events/{id}/stage-files/{asset_id}/download/` | `api_v1_admin_events_stage_files_download_retrieve` | ok | H |
| GET | `/admin/events/{id}/stage-forms/` | `api_v1_admin_events_stage_forms_list` | ok | H |
| POST | `/admin/events/{id}/stage-forms/` | `api_v1_admin_events_stage_forms_create` | ok | H S? |
| GET | `/admin/events/{id}/stage-forms/{stage_form_id}/` | `api_v1_admin_events_stage_forms_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/stage-forms/{stage_form_id}/` | `api_v1_admin_events_stage_forms_partial_update` | ok | H S? |
| POST | `/admin/events/{id}/stage-forms/{stage_form_id}/activate/` | `api_v1_admin_events_stage_forms_activate_create` | ok | H S? |
| POST | `/admin/events/{id}/stage-forms/{stage_form_id}/publish/` | `api_v1_admin_events_stage_forms_publish_create` | ok | H S? |
| POST | `/admin/events/{id}/stage-forms/{stage_form_id}/retire/` | `api_v1_admin_events_stage_forms_retire_create` | ok | H S? |
| POST | `/admin/events/{id}/stage-milestones/shortlist/` | `api_v1_admin_events_stage_milestones_shortlist_create` | ok | H S? |
| GET | `/admin/events/{id}/stage-responses/{response_id}/` | `api_v1_admin_events_stage_responses_retrieve` | ok | H |
| GET | `/admin/events/{id}/stage-responses/{response_id}/finance/` | `api_v1_admin_events_stage_responses_finance_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/events/{id}/submission-stages/` | `api_v1_admin_events_submission_stages_retrieve` | ok | H |
| PUT | `/admin/events/{id}/submission-stages/` | `api_v1_admin_events_submission_stages_update` | ok | H |
| POST | `/admin/events/{id}/submission-stages/{stage_id}/extensions/` | `api_v1_admin_events_submission_stages_extensions_create` | ok | H |
| GET | `/admin/events/{id}/submission-stages/{stage_id}/shortlist/` | `api_v1_admin_events_submission_stages_shortlist_retrieve` | ok | H |
| POST | `/admin/events/{id}/submission-stages/{stage_id}/shortlist/apply/` | `api_v1_admin_events_submission_stages_shortlist_apply_create` | ok | H |
| POST | `/admin/events/{id}/submission-stages/{stage_id}/shortlist/preview/` | `api_v1_admin_events_submission_stages_shortlist_preview_create` | ok | H |
| POST | `/admin/events/{id}/submission-stages/{stage_id}/shortlist/promote/` | `api_v1_admin_events_submission_stages_shortlist_promote_create` | ok | H |
| POST | `/admin/events/{id}/submission-stages/{stage_id}/shortlist/publish/` | `api_v1_admin_events_submission_stages_shortlist_publish_create` | ok | H |
| POST | `/admin/events/{id}/submission-stages/{stage_id}/triage/` | `api_v1_admin_events_submission_stages_triage_create` | ok | H |
| GET | `/admin/events/{id}/submissions/` | `api_v1_admin_events_submissions_list` | ok | H |
| GET | `/admin/events/{id}/submissions/integrity/` | `api_v1_admin_events_submissions_integrity_list` | ok | H |
| GET | `/admin/events/{id}/submissions/{submission_id}/` | `api_v1_admin_events_submissions_retrieve` | ok | H |
| POST | `/admin/events/{id}/submissions/{submission_id}/amend/` | `api_v1_admin_events_submissions_amend_create` | ok | H |
| GET | `/admin/events/{id}/submissions/{submission_id}/integrity/` | `api_v1_admin_events_submissions_integrity_retrieve` | ok | H |
| POST | `/admin/events/{id}/submissions/{submission_id}/reinstate/` | `api_v1_admin_events_submissions_reinstate_create` | ok | H |
| POST | `/admin/events/{id}/submissions/{submission_id}/triage/` | `api_v1_admin_events_submissions_triage_create` | ok | H |
| GET | `/admin/events/{id}/team-charges/missing/` | `api_v1_admin_events_team_charges_missing_retrieve` | ok | H |
| POST | `/admin/events/{id}/team-charges/{team_id}/raise/` | `api_v1_admin_events_team_charges_raise_create` | ok | H |
| GET | `/admin/events/{id}/teams-export/` | `api_v1_admin_events_teams_export_retrieve` | ok | H |
| POST | `/admin/events/{id}/teams-import/commit/` | `api_v1_admin_events_teams_import_commit_create` | ok | H |
| POST | `/admin/events/{id}/teams-import/preview/` | `api_v1_admin_events_teams_import_preview_create` | ok | H |
| GET | `/admin/events/{id}/teams/` | `api_v1_admin_events_teams_list` | ok | H |
| GET | `/admin/events/{id}/teams/{team_id}/` | `api_v1_admin_events_teams_retrieve` | ok | H |
| POST | `/admin/events/{id}/teams/{team_id}/delete/` | `api_v1_admin_events_teams_delete_create` | ok | H |
| POST | `/admin/events/{id}/teams/{team_id}/move-member/` | `api_v1_admin_events_teams_move_member_create` | ok | H |
| POST | `/admin/events/{id}/teams/{team_id}/rename/` | `api_v1_admin_events_teams_rename_create` | ok | H |
| POST | `/admin/events/{id}/teams/{team_id}/restore/` | `api_v1_admin_events_teams_restore_create` | ok | H |
| GET | `/admin/events/{id}/ticket-types/` | `api_v1_admin_events_ticket_types_retrieve` | ok | H |
| POST | `/admin/events/{id}/ticket-types/` | `api_v1_admin_events_ticket_types_create` | ok | H |
| GET | `/admin/events/{id}/tracks/` | `api_v1_admin_events_tracks_list` | ok | H |
| POST | `/admin/events/{id}/tracks/` | `api_v1_admin_events_tracks_create` | ok | H |
| GET | `/admin/events/{id}/tracks/{track_id}/` | `api_v1_admin_events_tracks_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/tracks/{track_id}/` | `api_v1_admin_events_tracks_partial_update` | ok | H |
| GET | `/admin/events/{id}/venue-fee/` | `api_v1_admin_events_venue_fee_retrieve` | ok | H |
| PUT | `/admin/events/{id}/venue-fee/` | `api_v1_admin_events_venue_fee_update` | ok | H |
| POST | `/admin/events/{id}/venue-fee/charge/` | `api_v1_admin_events_venue_fee_charge_create` | ok | H |
| GET | `/admin/events/{id}/volunteer-postings/` | `api_v1_admin_events_volunteer_postings_list` | ok | H |
| POST | `/admin/events/{id}/volunteer-postings/` | `api_v1_admin_events_volunteer_postings_create` | ok | H |
| GET | `/admin/events/{id}/volunteer-postings/{posting_id}/` | `api_v1_admin_events_volunteer_postings_retrieve` | ok | H |
| PATCH | `/admin/events/{id}/volunteer-postings/{posting_id}/` | `api_v1_admin_events_volunteer_postings_partial_update` | ok | H |
| GET | `/admin/events/{id}/website/` | `api_v1_admin_events_website_retrieve` | ok | H |
| PUT | `/admin/events/{id}/website/` | `api_v1_admin_events_website_update` | ok | H |
| POST | `/admin/events/{id}/website/assets/` | `api_v1_admin_events_website_assets_create` | ok | H |
| GET | `/admin/events/{id}/website/assets/{asset_id}` | `api_v1_admin_events_website_assets_retrieve` | ok | H |
| DELETE | `/admin/events/{id}/website/assets/{asset_id}` | `api_v1_admin_events_website_assets_destroy` | ok | H |
| POST | `/admin/events/{id}/website/release/` | `api_v1_admin_events_website_release_create` | ok | H |
| POST | `/admin/events/{id}/website/sessions/{slug}/delay/` | `api_v1_admin_events_website_sessions_delay_create` | ok | H |
| GET | `/admin/evidence/{id}` | `api_v1_admin_evidence_retrieve` | ok | H |
| POST | `/admin/guest-certification-grants/{id}/revoke` | `api_v1_admin_guest_certification_grants_revoke_create` | ok | H |
| GET | `/admin/id-programme-cards/{id}` | `api_v1_admin_id_programme_cards_retrieve` | ok | H |
| PATCH | `/admin/id-programme-cards/{id}` | `api_v1_admin_id_programme_cards_partial_update` | ok | H |
| DELETE | `/admin/id-programme-cards/{id}` | `api_v1_admin_id_programme_cards_destroy` | ok | H |
| GET | `/admin/id-programme-cards/{id}/download` | `api_v1_admin_id_programme_cards_download_retrieve` | ok | H |
| POST | `/admin/id-programme-cards/{id}/email` | `api_v1_admin_id_programme_cards_email_create` | ok | H |
| POST | `/admin/id-programme-cards/{id}/erase` | `api_v1_admin_id_programme_cards_erase_create` | ok | H |
| POST | `/admin/id-programme-cards/{id}/photo` | `api_v1_admin_id_programme_cards_photo_create` | ok | H |
| PUT | `/admin/id-programme-cards/{id}/photo` | `api_v1_admin_id_programme_cards_photo_update` | ok | H |
| POST | `/admin/id-programme-cards/{id}/photo-request` | `api_v1_admin_id_programme_cards_photo_request_create` | ok | H |
| GET | `/admin/id-programmes/{id}` | `api_v1_admin_id_programmes_retrieve` | ok | H |
| PATCH | `/admin/id-programmes/{id}` | `api_v1_admin_id_programmes_partial_update` | ok | H |
| DELETE | `/admin/id-programmes/{id}` | `api_v1_admin_id_programmes_destroy` | ok | H |
| GET | `/admin/id-programmes/{id}/approval` | `api_v1_admin_id_programmes_approval_retrieve` | ok | H |
| PUT | `/admin/id-programmes/{id}/approval` | `api_v1_admin_id_programmes_approval_update` | ok | H |
| POST | `/admin/id-programmes/{id}/archive` | `api_v1_admin_id_programmes_archive_create` | ok | H |
| GET | `/admin/id-programmes/{id}/card-jobs` | `api_v1_admin_id_programmes_card_jobs_list` | ok | H |
| POST | `/admin/id-programmes/{id}/card-jobs` | `api_v1_admin_id_programmes_card_jobs_create` | ok | H |
| POST | `/admin/id-programmes/{id}/card-jobs/preview` | `api_v1_admin_id_programmes_card_jobs_preview_create` | ok | H |
| GET | `/admin/id-programmes/{id}/cards` | `api_v1_admin_id_programmes_cards_list` | ok | H |
| POST | `/admin/id-programmes/{id}/cards` | `api_v1_admin_id_programmes_cards_create` | ok | H |
| POST | `/admin/id-programmes/{id}/cards/decide` | `api_v1_admin_id_programmes_cards_decide_create` | ok | H |
| GET | `/admin/id-programmes/{id}/design` | `api_v1_admin_id_programmes_design_retrieve` | ok | H |
| POST | `/admin/id-programmes/{id}/imports` | `api_v1_admin_id_programmes_imports_create` | ok | H |
| POST | `/admin/id-programmes/{id}/imports/preview` | `api_v1_admin_id_programmes_imports_preview_create` | ok | H |
| POST | `/admin/id-programmes/{id}/unarchive` | `api_v1_admin_id_programmes_unarchive_create` | ok | H |
| PATCH | `/admin/incident-actions/{id}` | `api_v1_admin_incident_actions_partial_update` | ok | H |
| GET | `/admin/incidents/{id}` | `api_v1_admin_incidents_retrieve` | ok | H |
| PATCH | `/admin/incidents/{id}` | `api_v1_admin_incidents_partial_update` | ok | H |
| POST | `/admin/incidents/{id}/actions` | `api_v1_admin_incidents_actions_create` | ok | H |
| GET | `/admin/incidents/{id}/assignees` | `api_v1_admin_incidents_assignees_retrieve` | ok | H |
| DELETE | `/admin/induction-links/{id}` | `api_v1_admin_induction_links_destroy` | ok | H |
| GET | `/admin/inventory/needs-fix` | `api_v1_admin_inventory_needs_fix_list` | ok | H? |
| GET | `/admin/inventory/{id}` | `api_v1_admin_inventory_retrieve` | ok | H |
| PATCH | `/admin/inventory/{id}` | `api_v1_admin_inventory_partial_update` | ok | H |
| POST | `/admin/inventory/{id}/adjust-quantity` | `api_v1_admin_inventory_adjust_quantity_create` | ok | H |
| GET | `/admin/inventory/{id}/chain-of-custody` | `api_v1_admin_inventory_chain_of_custody_retrieve` | ok | H |
| GET | `/admin/inventory/{id}/convert-tracking` | `api_v1_admin_inventory_convert_tracking_retrieve` | ok | H |
| POST | `/admin/inventory/{id}/convert-tracking` | `api_v1_admin_inventory_convert_tracking_create` | ok | H |
| POST | `/admin/inventory/{id}/image` | `api_v1_admin_inventory_image_create` | ok | H |
| PUT | `/admin/inventory/{id}/image` | `api_v1_admin_inventory_image_update` | ok | H |
| DELETE | `/admin/inventory/{id}/image` | `api_v1_admin_inventory_image_destroy` | ok | H |
| GET | `/admin/inventory/{id}/lending-history` | `api_v1_admin_inventory_lending_history_retrieve` | ok | H |
| POST | `/admin/inventory/{id}/needs-fix` | `api_v1_admin_inventory_needs_fix_create` | ok | H |
| GET | `/admin/inventory/{id}/qr-history` | `api_v1_admin_inventory_qr_history_retrieve` | ok | H |
| GET | `/admin/inventory/{product_pk}/assets` | `api_v1_admin_inventory_assets_list` | ok | H |
| POST | `/admin/invitation-requests/{id}/decline` | `api_v1_admin_invitation_requests_decline_create` | ok | H |
| POST | `/admin/invitation-requests/{id}/invite` | `api_v1_admin_invitation_requests_invite_create` | ok | H |
| GET | `/admin/issues/{id}` | `api_v1_admin_issues_retrieve` | ok | H |
| POST | `/admin/issues/{id}/approve` | `api_v1_admin_issues_approve_create` | ok | H |
| POST | `/admin/issues/{id}/assign` | `api_v1_admin_issues_assign_create` | ok | H |
| POST | `/admin/issues/{id}/close` | `api_v1_admin_issues_close_create` | ok | H |
| POST | `/admin/issues/{id}/dispatch` | `api_v1_admin_issues_dispatch_create` | ok | H |
| POST | `/admin/issues/{id}/fix` | `api_v1_admin_issues_fix_create` | ok | H |
| POST | `/admin/issues/{id}/parts` | `api_v1_admin_issues_parts_create` | ok | H |
| POST | `/admin/issues/{id}/payout` | `api_v1_admin_issues_payout_create` | ok | H |
| POST | `/admin/issues/{id}/quote` | `api_v1_admin_issues_quote_create` | ok | H |
| POST | `/admin/issues/{id}/reject` | `api_v1_admin_issues_reject_create` | ok | H |
| POST | `/admin/issues/{id}/start` | `api_v1_admin_issues_start_create` | ok | H |
| POST | `/admin/issues/{id}/triage` | `api_v1_admin_issues_triage_create` | ok | H |
| POST | `/admin/issues/{id}/unassign` | `api_v1_admin_issues_unassign_create` | ok | H |
| POST | `/admin/issues/{id}/work-log` | `api_v1_admin_issues_work_log_create` | ok | H |
| GET | `/admin/kiosk-replays/{id}/` | `api_v1_admin_kiosk_replays_retrieve` | ok | H |
| POST | `/admin/kiosk-replays/{id}/resolve/` | `api_v1_admin_kiosk_replays_resolve_create` | ok | H |
| GET | `/admin/kiosk-stations/{id}/` | `api_v1_admin_kiosk_stations_retrieve` | ok | H |
| DELETE | `/admin/kiosk-stations/{id}/` | `api_v1_admin_kiosk_stations_destroy` | ok | H |
| POST | `/admin/kiosk-stations/{id}/reveal/` | `api_v1_admin_kiosk_stations_reveal_create` | ok | H |
| POST | `/admin/kiosk-stations/{id}/rotate/` | `api_v1_admin_kiosk_stations_rotate_create` | ok | H |
| POST | `/admin/machine-access/{id}/revoke` | `api_v1_admin_machine_access_revoke_create` | ok | H |
| POST | `/admin/machine-service/batches/{id}/complete` | `api_v1_admin_machine_service_batches_complete_create` | ok | H |
| GET | `/admin/machine-service/consumable-pools/{id}` | `api_v1_admin_machine_service_consumable_pools_retrieve` | ok | H |
| PATCH | `/admin/machine-service/consumable-pools/{id}` | `api_v1_admin_machine_service_consumable_pools_partial_update` | ok | H |
| POST | `/admin/machine-service/consumable-pools/{id}/adjustments` | `api_v1_admin_machine_service_consumable_pools_adjustments_create` | ok | H |
| DELETE | `/admin/machine-service/files/{id}` | `api_v1_admin_machine_service_files_destroy` | ok | H |
| GET | `/admin/machine-service/files/{id}/url` | `api_v1_admin_machine_service_files_url_retrieve` | ok | H |
| POST | `/admin/machine-service/payments/{id}/mark-offline` | `api_v1_admin_machine_service_payments_mark_offline_create` | ok | H |
| POST | `/admin/machine-service/payments/{id}/waive` | `api_v1_admin_machine_service_payments_waive_create` | ok | H |
| GET | `/admin/machine-service/requests/{id}` | `api_v1_admin_machine_service_requests_retrieve` | ok | H |
| POST | `/admin/machine-service/requests/{id}/accept` | `api_v1_admin_machine_service_requests_accept_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/assign` | `api_v1_admin_machine_service_requests_assign_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/cancel` | `api_v1_admin_machine_service_requests_cancel_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/close-failed` | `api_v1_admin_machine_service_requests_close_failed_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/collect` | `api_v1_admin_machine_service_requests_collect_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/complete` | `api_v1_admin_machine_service_requests_complete_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/fail` | `api_v1_admin_machine_service_requests_fail_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/files/finalize` | `api_v1_admin_machine_service_requests_files_finalize_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/files/presign` | `api_v1_admin_machine_service_requests_files_presign_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/queue-now` | `api_v1_admin_machine_service_requests_queue_now_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/quote` | `api_v1_admin_machine_service_requests_quote_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/reject` | `api_v1_admin_machine_service_requests_reject_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/reorder` | `api_v1_admin_machine_service_requests_reorder_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/reprint` | `api_v1_admin_machine_service_requests_reprint_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/request-changes` | `api_v1_admin_machine_service_requests_request_changes_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/start` | `api_v1_admin_machine_service_requests_start_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/uncollected` | `api_v1_admin_machine_service_requests_uncollected_create` | ok | H |
| POST | `/admin/machine-service/requests/{id}/urgent` | `api_v1_admin_machine_service_requests_urgent_create` | ok | H |
| POST | `/admin/machine-sessions/{id}/amend` | `api_v1_admin_machine_sessions_amend_create` | ok | H |
| POST | `/admin/machine-sessions/{id}/assign` | `api_v1_admin_machine_sessions_assign_create` | ok | H |
| POST | `/admin/machine-sessions/{id}/confirm` | `api_v1_admin_machine_sessions_confirm_create` | ok | H |
| POST | `/admin/machine-sessions/{id}/stop` | `api_v1_admin_machine_sessions_stop_create` | ok | H |
| GET | `/admin/machine-type-integrations/{id}` | `api_v1_admin_machine_type_integrations_retrieve` | ok | H |
| PATCH | `/admin/machine-type-integrations/{id}` | `api_v1_admin_machine_type_integrations_partial_update` | ok | H |
| DELETE | `/admin/machine-type-integrations/{id}` | `api_v1_admin_machine_type_integrations_destroy` | ok | H |
| DELETE | `/admin/machines/documents/{id}` | `api_v1_admin_machines_documents_destroy` | ok | H |
| GET | `/admin/machines/documents/{id}/url` | `api_v1_admin_machines_documents_url_retrieve` | ok | H |
| GET | `/admin/machines/{id}` | `api_v1_admin_machines_retrieve` | ok | H |
| PATCH | `/admin/machines/{id}` | `api_v1_admin_machines_partial_update` | ok | H |
| GET | `/admin/machines/{id}/consumable-candidates` | `api_v1_admin_machines_consumable_candidates_list` | ok | H |
| GET | `/admin/machines/{id}/consumables` | `api_v1_admin_machines_consumables_list` | ok | H |
| POST | `/admin/machines/{id}/consumables` | `api_v1_admin_machines_consumables_create` | ok | H |
| DELETE | `/admin/machines/{id}/consumables/{cid}` | `api_v1_admin_machines_consumables_destroy` | ok | H |
| POST | `/admin/machines/{id}/consumables/{cid}/log` | `api_v1_admin_machines_consumables_log_create` | ok | H |
| GET | `/admin/machines/{id}/documents` | `api_v1_admin_machines_documents_list` | ok | H |
| POST | `/admin/machines/{id}/documents` | `api_v1_admin_machines_documents_create` | ok | H |
| POST | `/admin/machines/{id}/documents/presign` | `api_v1_admin_machines_documents_presign_create` | ok | H |
| GET | `/admin/machines/{id}/downtime` | `api_v1_admin_machines_downtime_retrieve` | ok | H |
| PATCH | `/admin/machines/{id}/downtime` | `api_v1_admin_machines_downtime_partial_update` | ok | H |
| GET | `/admin/machines/{id}/error-logs` | `api_v1_admin_machines_error_logs_list` | ok | H |
| POST | `/admin/machines/{id}/error-logs` | `api_v1_admin_machines_error_logs_create` | ok | H |
| POST | `/admin/machines/{id}/image` | `api_v1_admin_machines_image_create` | ok | H |
| PUT | `/admin/machines/{id}/image` | `api_v1_admin_machines_image_update` | ok | H |
| DELETE | `/admin/machines/{id}/image` | `api_v1_admin_machines_image_destroy` | ok | H |
| GET | `/admin/machines/{id}/lockout` | `api_v1_admin_machines_lockout_retrieve` | ok | H |
| PATCH | `/admin/machines/{id}/open-access` | `api_v1_admin_machines_open_access_partial_update` | ok | H |
| GET | `/admin/machines/{id}/operator-candidates` | `api_v1_admin_machines_operator_candidates_list` | ok | H |
| GET | `/admin/machines/{id}/operators` | `api_v1_admin_machines_operators_list` | ok | H |
| POST | `/admin/machines/{id}/operators` | `api_v1_admin_machines_operators_create` | ok | H S |
| PATCH | `/admin/machines/{id}/operators/{user_pk}` | `api_v1_admin_machines_operators_partial_update` | ok | H S |
| DELETE | `/admin/machines/{id}/operators/{user_pk}` | `api_v1_admin_machines_operators_destroy` | ok | H S |
| GET | `/admin/machines/{id}/publicity` | `api_v1_admin_machines_publicity_retrieve` | ok | H |
| PATCH | `/admin/machines/{id}/publicity` | `api_v1_admin_machines_publicity_partial_update` | ok | H |
| GET | `/admin/machines/{id}/required-quiz` | `api_v1_admin_machines_required_quiz_retrieve` | ok | H |
| PATCH | `/admin/machines/{id}/required-quiz` | `api_v1_admin_machines_required_quiz_partial_update` | ok | H |
| POST | `/admin/machines/{id}/retire` | `api_v1_admin_machines_retire_create` | ok | H |
| POST | `/admin/machines/{id}/set-status` | `api_v1_admin_machines_set_status_create` | ok | H |
| GET | `/admin/machines/{id}/tagout` | `api_v1_admin_machines_tagout_retrieve` | ok | H |
| POST | `/admin/machines/{id}/tagout` | `api_v1_admin_machines_tagout_create` | ok | H |
| POST | `/admin/machines/{id}/tagout/release` | `api_v1_admin_machines_tagout_release_create` | ok | H |
| POST | `/admin/machines/{id}/unretire` | `api_v1_admin_machines_unretire_create` | ok | H |
| GET | `/admin/machines/{id}/usage` | `api_v1_admin_machines_usage_list` | ok | H |
| POST | `/admin/machines/{id}/usage` | `api_v1_admin_machines_usage_create` | ok | H |
| GET | `/admin/machines/{id}/usage-candidates` | `api_v1_admin_machines_usage_candidates_retrieve` | ok | H |
| GET | `/admin/machines/{id}/warranty` | `api_v1_admin_machines_warranty_retrieve` | ok | H |
| PUT | `/admin/machines/{id}/warranty` | `api_v1_admin_machines_warranty_update` | ok | H |
| DELETE | `/admin/maintenance/log-documents/{id}/` | `api_v1_admin_maintenance_log_documents_destroy` | ok | H |
| GET | `/admin/maintenance/log-documents/{id}/url/` | `api_v1_admin_maintenance_log_documents_url_retrieve` | ok | H |
| POST | `/admin/maintenance/logs/{id}/documents/` | `api_v1_admin_maintenance_logs_documents_create` | ok | H |
| POST | `/admin/maintenance/logs/{id}/documents/presign/` | `api_v1_admin_maintenance_logs_documents_presign_create` | ok | H |
| PATCH | `/admin/maintenance/schedules/{id}/` | `api_v1_admin_maintenance_schedules_partial_update` | ok | H |
| POST | `/admin/maintenance/schedules/{id}/deactivate/` | `api_v1_admin_maintenance_schedules_deactivate_create` | ok | H |
| POST | `/admin/maintenance/schedules/{id}/run` | `api_v1_admin_maintenance_schedules_run_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/accepted-requests` | `api_v1_admin_makerspace_accepted_requests_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/accountability` | `api_v1_admin_makerspace_accountability_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/active-loans` | `api_v1_admin_makerspace_active_loans_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/activity` | `api_v1_admin_makerspace_activity_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/activity/people` | `api_v1_admin_makerspace_activity_people_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/adapter-credentials` | `api_v1_admin_makerspace_adapter_credentials_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/adapter-credentials` | `api_v1_admin_makerspace_adapter_credentials_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/adapters` | `api_v1_admin_makerspace_adapters_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/allowances` | `api_v1_admin_makerspace_allowances_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/analytics/active-loans` | `api_v1_admin_makerspace_analytics_active_loans_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/booking-utilization` | `api_v1_admin_makerspace_analytics_booking_utilization_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/damaged-lost` | `api_v1_admin_makerspace_analytics_damaged_lost_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/damaged-missing` | `api_v1_admin_makerspace_analytics_damaged_missing_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/event-attendance` | `api_v1_admin_makerspace_analytics_event_attendance_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/fablab-health` | `api_v1_admin_makerspace_analytics_fablab_health_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/machine-usage` | `api_v1_admin_makerspace_analytics_machine_usage_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/maintenance-activity` | `api_v1_admin_makerspace_analytics_maintenance_activity_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/member-activity` | `api_v1_admin_makerspace_analytics_member_activity_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/most-lent` | `api_v1_admin_makerspace_analytics_most_lent_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/payment-reconciliation` | `api_v1_admin_makerspace_analytics_payment_reconciliation_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/qr-scans` | `api_v1_admin_makerspace_analytics_qr_scans_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/recently-added` | `api_v1_admin_makerspace_analytics_recently_added_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/returns` | `api_v1_admin_makerspace_analytics_returns_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/summary` | `api_v1_admin_makerspace_analytics_summary_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/taken-items` | `api_v1_admin_makerspace_analytics_taken_items_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/top-borrowers` | `api_v1_admin_makerspace_analytics_top_borrowers_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/analytics/{report_key}` | `api_v1_admin_makerspace_analytics_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/anthias-players` | `api_v1_admin_makerspace_anthias_players_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/anthias-players` | `api_v1_admin_makerspace_anthias_players_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/anthias-players/{id}` | `api_v1_admin_makerspace_anthias_players_partial_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/anthias-players/{id}` | `api_v1_admin_makerspace_anthias_players_destroy` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/anthias-players/{id}/sync` | `api_v1_admin_makerspace_anthias_players_sync_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/anthias-players/{id}/test` | `api_v1_admin_makerspace_anthias_players_test_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/api-client-scopes` | `api_v1_admin_makerspace_api_client_scopes_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/api-clients` | `api_v1_admin_makerspace_api_clients_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/api-clients` | `api_v1_admin_makerspace_api_clients_create` | ok | H S |
| GET | `/admin/makerspace/{makerspace_id}/api-settings` | `api_v1_admin_makerspace_api_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/api-settings` | `api_v1_admin_makerspace_api_settings_partial_update` | ok | H S |
| GET | `/admin/makerspace/{makerspace_id}/archive-requests` | `api_v1_admin_makerspace_archive_requests_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/archive-requests` | `api_v1_admin_makerspace_archive_requests_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/archive-requests/{id}/withdraw` | `api_v1_admin_makerspace_archive_requests_withdraw_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/area-overview/{section}` | `api_v1_admin_makerspace_area_overview_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/audit-verifications` | `api_v1_admin_makerspace_audit_verifications_list` | ok | H P |
| POST | `/admin/makerspace/{makerspace_id}/audit-verifications` | `api_v1_admin_makerspace_audit_verifications_create` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/audit-verifications/{run_id}` | `api_v1_admin_makerspace_audit_verifications_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/backup-status` | `api_v1_admin_makerspace_backup_status_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/billing-settings` | `api_v1_admin_makerspace_billing_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/billing-settings` | `api_v1_admin_makerspace_billing_settings_partial_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/billing/cash-handovers` | `api_v1_admin_makerspace_billing_cash_handovers_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/billing/collection-sheet` | `api_v1_admin_makerspace_billing_collection_sheet_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/billing/tax` | `api_v1_admin_makerspace_billing_tax_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/billing/tax` | `api_v1_admin_makerspace_billing_tax_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/billing/tax/gstr1.json` | `api_v1_admin_makerspace_billing_tax_gstr1.json_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/billing/tax/preview` | `api_v1_admin_makerspace_billing_tax_preview_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/billing/tax/validate-gstin` | `api_v1_admin_makerspace_billing_tax_validate_gstin_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/capture-flags` | `api_v1_admin_makerspace_capture_flags_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/capture-flags/{flag_id}/resolve` | `api_v1_admin_makerspace_capture_flags_resolve_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/categories` | `api_v1_admin_makerspace_categories_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/categories` | `api_v1_admin_makerspace_categories_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/certification-types` | `api_v1_admin_makerspace_certification_types_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/certification-types` | `api_v1_admin_makerspace_certification_types_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/chat-templates` | `api_v1_admin_makerspace_chat_templates_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/chat-templates` | `api_v1_admin_makerspace_chat_templates_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/chat-templates/{id}` | `api_v1_admin_makerspace_chat_templates_partial_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/chat-templates/{id}` | `api_v1_admin_makerspace_chat_templates_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/consumables` | `api_v1_admin_makerspace_consumables_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/consumables/planned-shortages` | `api_v1_admin_makerspace_consumables_planned_shortages_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/consumables/{id}/equipment-sources` | `api_v1_admin_makerspace_consumables_equipment_sources_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/consumables/{id}/use` | `api_v1_admin_makerspace_consumables_use_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/containers` | `api_v1_admin_makerspace_containers_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/containers` | `api_v1_admin_makerspace_containers_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/cover` | `api_v1_admin_makerspace_cover_create` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/cover` | `api_v1_admin_makerspace_cover_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/cover` | `api_v1_admin_makerspace_cover_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/dashboard` | `api_v1_admin_makerspace_dashboard_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/dashboard/attention` | `api_v1_admin_makerspace_dashboard_attention_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/data-exports` | `api_v1_admin_makerspace_data_exports_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/data-exports` | `api_v1_admin_makerspace_data_exports_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/data-exports/{job_id}` | `api_v1_admin_makerspace_data_exports_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/data-exports/{job_id}/download-url` | `api_v1_admin_makerspace_data_exports_download_url_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspace/{makerspace_id}/device-printer-bindings` | `api_v1_admin_makerspace_device_printer_bindings_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/device-printer-bindings` | `api_v1_admin_makerspace_device_printer_bindings_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/devices` | `api_v1_admin_makerspace_devices_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/devices` | `api_v1_admin_makerspace_devices_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/direct-loan-due` | `api_v1_admin_makerspace_direct_loan_due_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/direct-loan-members` | `api_v1_admin_makerspace_direct_loan_members_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/direct-loans` | `api_v1_admin_makerspace_direct_loans_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/direct-loans` | `api_v1_admin_makerspace_direct_loans_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/booking-context` | `api_v1_admin_makerspace_direct_loans_booking_context_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/booking-context` | `api_v1_admin_makerspace_direct_loans_booking_context_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/booking-context` | `api_v1_admin_makerspace_direct_loans_booking_context_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/event-context` | `api_v1_admin_makerspace_direct_loans_event_context_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/event-context` | `api_v1_admin_makerspace_direct_loans_event_context_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/event-context` | `api_v1_admin_makerspace_direct_loans_event_context_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/disputes` | `api_v1_admin_makerspace_disputes_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/disputes/{dispute_id}` | `api_v1_admin_makerspace_disputes_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/domain-settings/{domain}` | `api_v1_admin_makerspace_domain_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/domain-settings/{domain}` | `api_v1_admin_makerspace_domain_settings_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations` | `api_v1_admin_makerspace_donations_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations` | `api_v1_admin_makerspace_donations_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations/campaigns` | `api_v1_admin_makerspace_donations_campaigns_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/campaigns` | `api_v1_admin_makerspace_donations_campaigns_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/donations/campaigns/{id}` | `api_v1_admin_makerspace_donations_campaigns_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations/donors` | `api_v1_admin_makerspace_donations_donors_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations/export.csv` | `api_v1_admin_makerspace_donations_export.csv_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations/pledges` | `api_v1_admin_makerspace_donations_pledges_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/pledges/{id}` | `api_v1_admin_makerspace_donations_pledges_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations/settings` | `api_v1_admin_makerspace_donations_settings_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/donations/settings` | `api_v1_admin_makerspace_donations_settings_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/{id}/cancel` | `api_v1_admin_makerspace_donations_cancel_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/{id}/claim/confirm` | `api_v1_admin_makerspace_donations_claim_confirm_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/{id}/claim/reject` | `api_v1_admin_makerspace_donations_claim_reject_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/{id}/receipt/reissue` | `api_v1_admin_makerspace_donations_receipt_reissue_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/donations/{id}/return` | `api_v1_admin_makerspace_donations_return_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/donations/{id}/tax-receipt.pdf` | `api_v1_admin_makerspace_donations_tax_receipt.pdf_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/email-logs` | `api_v1_admin_makerspace_email_logs_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/email-logs/{id}/retry` | `api_v1_admin_makerspace_email_logs_retry_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/email-templates` | `api_v1_admin_makerspace_email_templates_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/email-templates/preview` | `api_v1_admin_makerspace_email_templates_preview_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/email-templates/{stream}/{audience}/{key}` | `api_v1_admin_makerspace_email_templates_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/email-templates/{stream}/{audience}/{key}` | `api_v1_admin_makerspace_email_templates_partial_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/email-templates/{stream}/{audience}/{key}/reset` | `api_v1_admin_makerspace_email_templates_reset_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/email-templates/{stream}/{audience}/{key}/types/{machine_type_id}` | `api_v1_admin_makerspace_email_templates_types_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/email-templates/{stream}/{audience}/{key}/types/{machine_type_id}` | `api_v1_admin_makerspace_email_templates_types_partial_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/email-templates/{stream}/{audience}/{key}/types/{machine_type_id}/reset` | `api_v1_admin_makerspace_email_templates_types_reset_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/email/test` | `api_v1_admin_makerspace_email_test_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/equipment-kits` | `api_v1_admin_makerspace_equipment_kits_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/equipment-kits` | `api_v1_admin_makerspace_equipment_kits_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}` | `api_v1_admin_makerspace_equipment_kit_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}/archive` | `api_v1_admin_makerspace_equipment_kits_archive_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}/publication` | `api_v1_admin_makerspace_equipment_kits_publication_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}/versions` | `api_v1_admin_makerspace_equipment_kits_versions_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/equipment-requests/contextual` | `api_v1_admin_makerspace_equipment_requests_contextual_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/event-money-settings` | `api_v1_admin_makerspace_event_money_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/event-money-settings` | `api_v1_admin_makerspace_event_money_settings_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/event-registration-queue` | `api_v1_admin_makerspace_event_registration_queue_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/event-room-choices` | `api_v1_admin_makerspace_event_room_choices_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/with-room` | `api_v1_admin_makerspace_events_with_room_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/booking-link` | `api_v1_admin_makerspace_events_booking_link_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/booking-link` | `api_v1_admin_makerspace_events_booking_link_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/booking-link/replacement` | `api_v1_admin_makerspace_events_booking_link_replacement_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-availability` | `api_v1_admin_makerspace_events_equipment_availability_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-desk` | `api_v1_admin_makerspace_events_equipment_desk_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-desk` | `api_v1_admin_makerspace_events_equipment_desk_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-kits` | `api_v1_admin_makerspace_events_equipment_kits_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-plan` | `api_v1_admin_makerspace_events_equipment_plan_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-request-products` | `api_v1_admin_makerspace_events_equipment_request_products_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/machine-use` | `api_v1_admin_makerspace_events_machine_use_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/machine-use/{link_id}/cost` | `api_v1_admin_makerspace_events_machine_use_cost_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/venue` | `api_v1_admin_makerspace_events_venue_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines` | `api_v1_admin_makerspace_events_workshop_machines_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines` | `api_v1_admin_makerspace_events_workshop_machines_create` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines/{link_id}` | `api_v1_admin_makerspace_events_workshop_machines_destroy` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines/{link_id}/replacement` | `api_v1_admin_makerspace_events_workshop_machines_replacement_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/finance/access` | `api_v1_admin_makerspace_finance_access_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/finance/accounting-export` | `api_v1_admin_makerspace_finance_accounting_export_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspace/{makerspace_id}/finance/entries` | `api_v1_admin_makerspace_finance_entries_list` | ok | H P |
| POST | `/admin/makerspace/{makerspace_id}/finance/entries` | `api_v1_admin_makerspace_finance_entries_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/finance/entries/{entry_id}` | `api_v1_admin_makerspace_finance_entries_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/finance/entries/{entry_id}/receipt-url` | `api_v1_admin_makerspace_finance_entries_receipt_url_retrieve` | ok | H P |
| POST | `/admin/makerspace/{makerspace_id}/finance/entries/{entry_id}/void` | `api_v1_admin_makerspace_finance_entries_void_create` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/finance/events/{event_id}` | `api_v1_admin_makerspace_finance_events_list` | web-only | 403 `full_session_required`: browser only |
| PUT | `/admin/makerspace/{makerspace_id}/finance/events/{event_id}/budget` | `api_v1_admin_makerspace_finance_events_budget_update` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspace/{makerspace_id}/finance/events/{event_id}/linked` | `finance_event_linked_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/finance/opening-balances` | `api_v1_admin_makerspace_finance_opening_balances_list` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/finance/opening-balances` | `api_v1_admin_makerspace_finance_opening_balances_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/finance/receipt-upload` | `api_v1_admin_makerspace_finance_receipt_upload_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/finance/summary` | `api_v1_admin_makerspace_finance_summary_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/hosting-invoices` | `api_v1_admin_makerspace_hosting_invoices_list` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/hosting-invoices` | `api_v1_admin_makerspace_hosting_invoices_partial_update` | ok | H S |
| POST | `/admin/makerspace/{makerspace_id}/hosting-invoices/{invoice_id}/checkout` | `api_v1_admin_makerspace_hosting_invoices_checkout_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/hosting-plan` | `api_v1_admin_makerspace_hosting_plan_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/integration-health` | `api_v1_admin_makerspace_integration_health_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/inventory` | `api_v1_admin_makerspace_inventory_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/inventory` | `api_v1_admin_makerspace_inventory_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/inventory/export` | `api_v1_admin_makerspace_inventory_export_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/inventory/import/apply` | `api_v1_admin_makerspace_inventory_import_apply_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/inventory/import/jobs` | `api_v1_admin_makerspace_inventory_import_jobs_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/inventory/import/jobs/{job_id}` | `api_v1_admin_makerspace_inventory_import_jobs_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/inventory/import/preview` | `api_v1_admin_makerspace_inventory_import_preview_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/inventory/import/sheet` | `api_v1_admin_makerspace_inventory_import_sheet_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/inventory/reorder-draft` | `api_v1_admin_makerspace_inventory_reorder_draft_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/inventory/reorder-suggestions` | `api_v1_admin_makerspace_inventory_reorder_suggestions_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/kiosk-replays/` | `api_v1_admin_makerspace_kiosk_replays_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/kiosk-stations/` | `api_v1_admin_makerspace_kiosk_stations_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/kiosk-stations/` | `api_v1_admin_makerspace_kiosk_stations_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/kit-checklist-preview` | `api_v1_admin_makerspace_kit_checklist_preview_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/ledger` | `api_v1_admin_makerspace_ledger_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/ledger/export` | `api_v1_admin_makerspace_ledger_export_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/legal-pages/{slug}` | `api_v1_admin_makerspace_legal_pages_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/legal-pages/{slug}` | `api_v1_admin_makerspace_legal_pages_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/limits` | `api_v1_admin_makerspace_limits_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/loan-reservation-policy` | `api_v1_admin_makerspace_loan_reservation_policy_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/loan-reservation-policy` | `api_v1_admin_makerspace_loan_reservation_policy_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/loans/{id}/renew` | `api_v1_admin_makerspace_loans_renew_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/logo` | `api_v1_admin_makerspace_logo_create` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/logo` | `api_v1_admin_makerspace_logo_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/logo` | `api_v1_admin_makerspace_logo_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-service-report` | `api_v1_admin_makerspace_machine_service_report_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-type-pricing` | `api_v1_admin_makerspace_machine_type_pricing_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/machine-type-pricing/{machine_type_id}` | `api_v1_admin_makerspace_machine_type_pricing_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-types` | `api_v1_admin_makerspace_machine_types_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/machine-types` | `api_v1_admin_makerspace_machine_types_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/machine-types/{id}` | `api_v1_admin_makerspace_machine_types_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-types/{machine_type_id}/adapter-profile` | `api_v1_admin_makerspace_machine_types_adapter_profile_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/machine-types/{machine_type_id}/adapter-profile` | `api_v1_admin_makerspace_machine_types_adapter_profile_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-types/{machine_type_id}/policy` | `api_v1_admin_makerspace_machine_types_policy_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/machine-types/{machine_type_id}/policy` | `api_v1_admin_makerspace_machine_types_policy_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-types/{type_id}/integration-status` | `api_v1_admin_makerspace_machine_types_integration_status_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-types/{type_id}/integrations` | `api_v1_admin_makerspace_machine_types_integrations_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/machine-types/{type_id}/integrations` | `api_v1_admin_makerspace_machine_types_integrations_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-use/events` | `api_v1_admin_makerspace_machine_use_events_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machine-use/{kind}/{id}/event` | `api_v1_admin_makerspace_machine_use_event_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/machine-use/{kind}/{id}/event` | `api_v1_admin_makerspace_machine_use_event_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/machines` | `api_v1_admin_makerspace_machines_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/machines` | `api_v1_admin_makerspace_machines_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/maintenance-overdue` | `api_v1_admin_makerspace_maintenance_overdue_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/members/{user_id}/included-hours` | `api_v1_admin_makerspace_members_included_hours_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/membership-invitations` | `api_v1_admin_makerspace_membership_invitations_create` | ok | H S |
| GET | `/admin/makerspace/{makerspace_id}/messaging-settings` | `api_v1_admin_makerspace_messaging_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/messaging-settings` | `api_v1_admin_makerspace_messaging_settings_partial_update` | ok | H S |
| POST | `/admin/makerspace/{makerspace_id}/messaging-settings/test` | `api_v1_admin_makerspace_messaging_settings_test_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/modules` | `api_v1_admin_makerspace_modules_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/modules/install` | `api_v1_admin_makerspace_modules_install_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/modules/uninstall` | `api_v1_admin_makerspace_modules_uninstall_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/modules/uninstall` | `api_v1_admin_makerspace_modules_uninstall_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/notification-destinations` | `api_v1_admin_makerspace_notification_destinations_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/notification-destinations` | `api_v1_admin_makerspace_notification_destinations_create` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/notification-destinations/{destination_id}` | `api_v1_admin_makerspace_notification_destinations_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/notification-destinations/{destination_id}` | `api_v1_admin_makerspace_notification_destinations_destroy` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/notification-destinations/{destination_id}/rotate-secret` | `api_v1_admin_makerspace_notification_destinations_rotate_secret_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/notification-recipient-rules` | `api_v1_admin_makerspace_notification_recipient_rules_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/notification-recipient-rules` | `api_v1_admin_makerspace_notification_recipient_rules_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/notification-recipients` | `api_v1_admin_makerspace_notification_recipients_list` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/notification-recipients` | `api_v1_admin_makerspace_notification_recipients_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/notification-rules` | `api_v1_admin_makerspace_notification_rules_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/notification-rules` | `api_v1_admin_makerspace_notification_rules_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/oauth-apps` | `api_v1_admin_makerspace_oauth_apps_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/oauth-apps` | `api_v1_admin_makerspace_oauth_apps_create` | ok | H S |
| GET | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/` | `api_v1_admin_makerspace_organizations_hours_bank_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/` | `api_v1_admin_makerspace_organizations_hours_bank_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/ledger/` | `api_v1_admin_makerspace_organizations_hours_bank_ledger_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/ledger/` | `api_v1_admin_makerspace_organizations_hours_bank_ledger_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/paid-claims` | `api_v1_admin_makerspace_paid_claims_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/paid-claims/{claim_id}/confirm` | `api_v1_admin_makerspace_paid_claims_confirm_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/paid-claims/{claim_id}/reject` | `api_v1_admin_makerspace_paid_claims_reject_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/payment-documents` | `api_v1_admin_makerspace_payment_documents_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/payment-documents/{document_id}/download-url` | `api_v1_admin_makerspace_payment_documents_download_url_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/payment-settings` | `api_v1_admin_makerspace_payment_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/payment-settings` | `api_v1_admin_makerspace_payment_settings_partial_update` | ok | H S? |
| POST | `/admin/makerspace/{makerspace_id}/payment-settings/connect/onboard` | `api_v1_admin_makerspace_payment_settings_connect_onboard_create` | ok | H S |
| GET | `/admin/makerspace/{makerspace_id}/payments` | `api_v1_admin_makerspace_payments_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/payments/area-queue` | `api_v1_admin_makerspace_payments_area_queue_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/payments/area-queue/claims` | `api_v1_admin_makerspace_payments_area_queue_claims_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/area-queue/claims/{claim_id}/confirm` | `api_v1_admin_makerspace_payments_area_queue_claims_confirm_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/area-queue/claims/{claim_id}/reject` | `api_v1_admin_makerspace_payments_area_queue_claims_reject_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/payments/area-queue/summary` | `api_v1_admin_makerspace_payments_area_queue_summary_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/bulk/mark-offline` | `api_v1_admin_makerspace_payments_bulk_mark_offline_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/bulk/waive` | `api_v1_admin_makerspace_payments_bulk_waive_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/amend-settlement` | `api_v1_admin_makerspace_payments_amend_settlement_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/area-pay-link` | `api_v1_admin_makerspace_payments_area_pay_link_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/area-reminder` | `api_v1_admin_makerspace_payments_area_reminder_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/mark-offline` | `api_v1_admin_makerspace_payments_mark_offline_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/pay-link` | `api_v1_admin_makerspace_payments_pay_link_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/refund` | `api_v1_admin_makerspace_payments_refund_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/refund-offline` | `api_v1_admin_makerspace_payments_refund_offline_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/refunds/{refund_id}/amend` | `api_v1_admin_makerspace_payments_refunds_amend_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/release-deposit` | `api_v1_admin_makerspace_payments_release_deposit_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/waive` | `api_v1_admin_makerspace_payments_waive_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/pending-requests` | `api_v1_admin_makerspace_pending_requests_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-displays` | `api_v1_admin_makerspace_presence_displays_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/presence-displays` | `api_v1_admin_makerspace_presence_displays_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/presence-displays/link` | `api_v1_admin_makerspace_presence_displays_link_provision_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/presence-displays/{id}` | `api_v1_admin_makerspace_presence_displays_partial_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/presence-displays/{id}` | `api_v1_admin_makerspace_presence_displays_destroy` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/presence-displays/{id}/link` | `api_v1_admin_makerspace_presence_displays_link_rotate_create` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/presence-displays/{id}/players` | `api_v1_admin_makerspace_presence_displays_players_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-now-config` | `api_v1_admin_makerspace_presence_now_config_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/presence-now-config` | `api_v1_admin_makerspace_presence_now_config_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/presence-sessions/check-in` | `api_v1_admin_makerspace_presence_sessions_check_in_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-sessions/check-in-guests` | `api_v1_admin_makerspace_presence_sessions_check_in_guests_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/presence-sessions/check-out` | `api_v1_admin_makerspace_presence_sessions_check_out_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-sessions/current` | `api_v1_admin_makerspace_presence_sessions_current_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-sessions/my-screen-privacy` | `api_v1_admin_makerspace_presence_sessions_my_screen_privacy_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/presence-sessions/my-screen-privacy` | `api_v1_admin_makerspace_presence_sessions_my_screen_privacy_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-sessions/privacy` | `api_v1_admin_makerspace_presence_sessions_privacy_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/presence-sessions/privacy` | `api_v1_admin_makerspace_presence_sessions_privacy_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/presence-sessions/{account_id}/related` | `api_v1_admin_makerspace_presence_sessions_related_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/price-drop-open-items` | `api_v1_admin_makerspace_price_drop_open_items_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/price-drop-open-items/settle` | `api_v1_admin_makerspace_price_drop_open_items_settle_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/pricing/currency` | `api_v1_admin_makerspace_pricing_currency_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/pricing/currency` | `api_v1_admin_makerspace_pricing_currency_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/pricing/discounts` | `api_v1_admin_makerspace_pricing_discounts_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/pricing/discounts` | `api_v1_admin_makerspace_pricing_discounts_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/pricing/discounts/{discount_id}` | `api_v1_admin_makerspace_pricing_discounts_partial_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/pricing/discounts/{discount_id}/archive` | `api_v1_admin_makerspace_pricing_discounts_archive_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/pricing/loans/rental-timing` | `api_v1_admin_makerspace_pricing_loans_rental_timing_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/pricing/loans/rental-timing` | `api_v1_admin_makerspace_pricing_loans_rental_timing_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/pricing/overrides/{target_type}/{target_id}` | `api_v1_admin_makerspace_pricing_overrides_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/pricing/overrides/{target_type}/{target_id}` | `api_v1_admin_makerspace_pricing_overrides_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/pricing/{domain}` | `api_v1_admin_makerspace_pricing_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/pricing/{domain}` | `api_v1_admin_makerspace_pricing_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/pricing/{domain}/impact` | `api_v1_admin_makerspace_pricing_impact_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/printer-jobs` | `api_v1_admin_makerspace_printer_jobs_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/printer-jobs` | `api_v1_admin_makerspace_printer_jobs_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/problem-reports` | `api_v1_admin_makerspace_problem_reports_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/problem-reports/{id}/resolve` | `api_v1_admin_makerspace_problem_reports_resolve_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/problem-reports/{id}/triage` | `api_v1_admin_makerspace_problem_reports_triage_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/profile` | `api_v1_admin_makerspace_profile_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/profile` | `api_v1_admin_makerspace_profile_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/public-closed-notice` | `api_v1_admin_makerspace_public_closed_notice_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/public-closed-notice` | `api_v1_admin_makerspace_public_closed_notice_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/public-stats-settings` | `api_v1_admin_makerspace_public_stats_settings_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/public-stats-settings` | `api_v1_admin_makerspace_public_stats_settings_update` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/public-stats-settings` | `api_v1_admin_makerspace_public_stats_settings_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/qr-print-batches` | `api_v1_admin_makerspace_qr_print_batches_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/qr-print-batches` | `api_v1_admin_makerspace_qr_print_batches_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/refund-cases` | `api_v1_admin_makerspace_refund_cases_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/refund-cases/{case_id}` | `api_v1_admin_makerspace_refund_cases_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/refund-cases/{case_id}/approve` | `api_v1_admin_makerspace_refund_cases_approve_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/refund-cases/{case_id}/decline` | `api_v1_admin_makerspace_refund_cases_decline_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/refund-policies` | `api_v1_admin_makerspace_refund_policies_list` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/refund-policies/membership/plans/{plan_id}` | `api_v1_admin_makerspace_refund_policies_membership_plans_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/refund-policies/membership/plans/{plan_id}` | `api_v1_admin_makerspace_refund_policies_membership_plans_destroy` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/refund-policies/{area}` | `api_v1_admin_makerspace_refund_policies_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/refund-policies/{area}` | `api_v1_admin_makerspace_refund_policies_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/related-facts/bookings/{booking_id}` | `api_v1_admin_makerspace_related_facts_bookings_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/related-facts/events/{event_id}` | `api_v1_admin_makerspace_related_facts_events_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/reminder-messaging` | `api_v1_admin_makerspace_reminder_messaging_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/reminder-messaging` | `api_v1_admin_makerspace_reminder_messaging_partial_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/reminder-messaging/preview` | `api_v1_admin_makerspace_reminder_messaging_preview_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/reports/catalog` | `api_v1_admin_makerspace_reports_catalog_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export` | `api_v1_admin_makerspace_reports_export_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/estimate` | `api_v1_admin_makerspace_reports_export_estimate_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/jobs` | `api_v1_admin_makerspace_reports_export_jobs_list` | ok | H P |
| POST | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/jobs` | `api_v1_admin_makerspace_reports_export_jobs_create` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/jobs/{job_id}` | `api_v1_admin_makerspace_reports_export_jobs_retrieve` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/jobs/{job_id}/download` | `api_v1_admin_makerspace_reports_export_jobs_download_retrieve` | ok | H P |
| POST | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/jobs/{job_id}/download` | `api_v1_admin_makerspace_reports_export_jobs_download_create` | ok | H P |
| POST | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export/jobs/{job_id}/download-ticket` | `api_v1_admin_makerspace_reports_export_jobs_download_ticket_create` | ok | H P |
| GET | `/admin/makerspace/{makerspace_id}/request-history` | `api_v1_admin_makerspace_request_history_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/requests-hub` | `api_v1_admin_makerspace_requests_hub_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/requests/send-reminders` | `api_v1_admin_makerspace_requests_send_reminders_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/requests/{id}/cancel` | `api_v1_admin_makerspace_requests_cancel_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/requests/{request_id}/accountability/{accountability_id}/charge` | `api_v1_admin_makerspace_requests_accountability_charge_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/requests/{request_id}/booking-context` | `api_v1_admin_makerspace_requests_booking_context_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/requests/{request_id}/booking-context` | `api_v1_admin_makerspace_requests_booking_context_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/requests/{request_id}/booking-context` | `api_v1_admin_makerspace_requests_booking_context_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/requests/{request_id}/charges` | `api_v1_admin_makerspace_requests_charges_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/requests/{request_id}/event-context` | `api_v1_admin_makerspace_requests_event_context_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/requests/{request_id}/event-context` | `api_v1_admin_makerspace_requests_event_context_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/requests/{request_id}/event-context` | `api_v1_admin_makerspace_requests_event_context_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/requests/{request_id}/fee-waivers` | `api_v1_admin_makerspace_requests_fee_waivers_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/requests/{request_id}/fee-waivers` | `api_v1_admin_makerspace_requests_fee_waivers_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/requests/{request_id}/fee-waivers/{waiver_id}/revoke` | `api_v1_admin_makerspace_requests_fee_waivers_revoke_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/return-policy` | `api_v1_admin_makerspace_return_policy_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/return-policy` | `api_v1_admin_makerspace_return_policy_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/schedule` | `api_v1_admin_makerspace_schedule_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/selfhost-move-request` | `api_v1_admin_makerspace_selfhost_move_request_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/selfhost-move-request` | `api_v1_admin_makerspace_selfhost_move_request_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/settings-authority/effective` | `api_v1_admin_makerspace_settings_authority_effective_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/settings-authority/grants` | `api_v1_admin_makerspace_settings_authority_grants_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/settings-authority/grants` | `api_v1_admin_makerspace_settings_authority_grants_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/settings-authority/locks` | `api_v1_admin_makerspace_settings_authority_locks_list` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/settings-authority/locks` | `api_v1_admin_makerspace_settings_authority_locks_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/settlements` | `api_v1_admin_makerspace_settlements_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/settlements/{confirmation_id}/confirm` | `api_v1_admin_makerspace_settlements_confirm_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/settlements/{confirmation_id}/reject` | `api_v1_admin_makerspace_settlements_reject_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/setup-areas` | `api_v1_admin_makerspace_setup_areas_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/setup-areas` | `api_v1_admin_makerspace_setup_areas_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/setup-state` | `api_v1_admin_makerspace_setup_state_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/shelf-checks` | `api_v1_admin_makerspace_shelf_checks_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/shelf-checks` | `api_v1_admin_makerspace_shelf_checks_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/shelf-pointer/clear` | `api_v1_admin_makerspace_shelf_pointer_clear_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/shelf-pointer/coverage` | `api_v1_admin_makerspace_shelf_pointer_coverage_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/shelf-pointer/locations` | `api_v1_admin_makerspace_shelf_pointer_locations_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/shelf-pointer/show` | `api_v1_admin_makerspace_shelf_pointer_show_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/space-pack` | `api_v1_admin_makerspace_space_pack_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/space-pack` | `api_v1_admin_makerspace_space_pack_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/spaces/{space_id}/equipment-kits` | `api_v1_admin_makerspace_spaces_equipment_kits_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/spaces/{space_id}/equipment-request-products` | `api_v1_admin_makerspace_spaces_equipment_request_products_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors` | `api_v1_admin_makerspace_sponsors_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors` | `api_v1_admin_makerspace_sponsors_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/charges/{id}/return` | `api_v1_admin_makerspace_sponsors_charges_return_create` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/sponsors/event-links/{id}` | `api_v1_admin_makerspace_sponsors_event_links_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/event-sponsors` | `api_v1_admin_makerspace_sponsors_event_sponsors_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/perks` | `api_v1_admin_makerspace_sponsors_perks_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/perks` | `api_v1_admin_makerspace_sponsors_perks_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/perks/{id}/fulfil` | `api_v1_admin_makerspace_sponsors_perks_fulfil_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/tiers` | `api_v1_admin_makerspace_sponsors_tiers_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/tiers` | `api_v1_admin_makerspace_sponsors_tiers_create` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/sponsors/tiers/{id}` | `api_v1_admin_makerspace_sponsors_tiers_partial_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/{id}` | `api_v1_admin_makerspace_sponsors_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/sponsors/{id}` | `api_v1_admin_makerspace_sponsors_partial_update` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/{id}/archive` | `api_v1_admin_makerspace_sponsors_archive_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/{id}/charges` | `api_v1_admin_makerspace_sponsors_charges_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/{id}/charges` | `api_v1_admin_makerspace_sponsors_charges_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/{id}/charges/event-options` | `api_v1_admin_makerspace_sponsors_charges_event_options_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/sponsors/{id}/event-links` | `api_v1_admin_makerspace_sponsors_event_links_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/{id}/event-links` | `api_v1_admin_makerspace_sponsors_event_links_create` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/{id}/logo` | `api_v1_admin_makerspace_sponsors_logo_create` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/sponsors/{id}/logo` | `api_v1_admin_makerspace_sponsors_logo_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/sponsors/{id}/logo` | `api_v1_admin_makerspace_sponsors_logo_destroy` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/sponsors/{id}/restore` | `api_v1_admin_makerspace_sponsors_restore_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/stock-transfers` | `api_v1_admin_makerspace_stock_transfers_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/stock-transfers` | `api_v1_admin_makerspace_stock_transfers_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/stocktake-policy` | `api_v1_admin_makerspace_stocktake_policy_retrieve` | ok | H |
| PUT | `/admin/makerspace/{makerspace_id}/stocktake-policy` | `api_v1_admin_makerspace_stocktake_policy_update` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/stocktake-schedules` | `api_v1_admin_makerspace_stocktake_schedules_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/stocktake-schedules` | `api_v1_admin_makerspace_stocktake_schedules_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/stocktake-schedules/{id}` | `api_v1_admin_makerspace_stocktake_schedules_retrieve` | ok | H |
| PATCH | `/admin/makerspace/{makerspace_id}/stocktake-schedules/{id}` | `api_v1_admin_makerspace_stocktake_schedules_partial_update` | ok | H |
| DELETE | `/admin/makerspace/{makerspace_id}/stocktake-schedules/{id}` | `api_v1_admin_makerspace_stocktake_schedules_destroy` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/stocktakes` | `api_v1_admin_makerspace_stocktakes_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/stocktakes` | `api_v1_admin_makerspace_stocktakes_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/subdomain-request` | `api_v1_admin_makerspace_subdomain_request_list` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/subdomain-request` | `api_v1_admin_makerspace_subdomain_request_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/usage` | `api_v1_admin_makerspace_usage_retrieve` | ok | H |
| POST | `/admin/makerspace/{makerspace_id}/verify-domain` | `api_v1_admin_makerspace_verify_domain_create` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/waitlist` | `api_v1_admin_makerspace_waitlist_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/warranties` | `api_v1_admin_makerspace_warranties_list` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/whatsapp-templates` | `api_v1_admin_makerspace_whatsapp_templates_retrieve` | ok | H |
| GET | `/admin/makerspace/{makerspace_id}/whatsapp-templates/catalog` | `api_v1_admin_makerspace_whatsapp_templates_catalog_list` | ok | H |
| GET | `/admin/makerspaces` | `api_v1_admin_makerspaces_list` | ok | H |
| POST | `/admin/makerspaces` | `api_v1_admin_makerspaces_create` | ok | H |
| GET | `/admin/makerspaces/{id}` | `api_v1_admin_makerspaces_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{id}` | `api_v1_admin_makerspaces_partial_update` | ok | H |
| GET | `/admin/makerspaces/{id}/public-page/` | `api_v1_admin_makerspaces_public_page_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{id}/public-page/` | `api_v1_admin_makerspaces_public_page_update` | ok | H |
| POST | `/admin/makerspaces/{id}/public-page/assets/` | `api_v1_admin_makerspaces_public_page_assets_create` | ok | H |
| GET | `/admin/makerspaces/{id}/public-page/assets/{asset_id}/` | `api_v1_admin_makerspaces_public_page_assets_retrieve` | ok | H |
| DELETE | `/admin/makerspaces/{id}/public-page/assets/{asset_id}/` | `api_v1_admin_makerspaces_public_page_assets_destroy` | ok | H |
| GET | `/admin/makerspaces/{id}/public-page/handle-availability/` | `api_v1_admin_makerspaces_public_page_handle_availability_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{id}/public-page/handle/` | `api_v1_admin_makerspaces_public_page_handle_update` | ok | H |
| DELETE | `/admin/makerspaces/{id}/public-page/handle/` | `api_v1_admin_makerspaces_public_page_handle_destroy` | ok | H |
| POST | `/admin/makerspaces/{id}/public-page/preview/` | `api_v1_admin_makerspaces_public_page_preview_create` | ok | H |
| POST | `/admin/makerspaces/{id}/public-page/publish/` | `api_v1_admin_makerspaces_public_page_publish_create` | ok | H |
| GET | `/admin/makerspaces/{id}/public-page/revisions/` | `api_v1_admin_makerspaces_public_page_revisions_retrieve` | ok | H |
| POST | `/admin/makerspaces/{id}/public-page/unpublish/` | `api_v1_admin_makerspaces_public_page_unpublish_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/booking-issues/` | `api_v1_admin_makerspaces_booking_issues_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/booking-machine-types/` | `api_v1_admin_makerspaces_booking_machine_types_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/bookings/` | `api_v1_admin_makerspaces_bookings_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-approval-levels` | `api_v1_admin_makerspaces_card_approval_levels_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/card-approval-levels` | `api_v1_admin_makerspaces_card_approval_levels_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-brand-kit` | `api_v1_admin_makerspaces_card_brand_kit_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/card-brand-kit` | `api_v1_admin_makerspaces_card_brand_kit_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-designs` | `api_v1_admin_makerspaces_card_designs_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/card-designs` | `api_v1_admin_makerspaces_card_designs_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-designs/titles` | `api_v1_admin_makerspaces_card_designs_titles_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-number-schemes` | `api_v1_admin_makerspaces_card_number_schemes_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/card-number-schemes` | `api_v1_admin_makerspaces_card_number_schemes_update` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/card-number-schemes/titles/{title_id}` | `api_v1_admin_makerspaces_card_number_schemes_titles_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/card-photo-batches` | `api_v1_admin_makerspaces_card_photo_batches_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}` | `api_v1_admin_makerspaces_card_photo_batches_retrieve` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}` | `api_v1_admin_makerspaces_card_photo_batches_destroy` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}/apply` | `api_v1_admin_makerspaces_card_photo_batches_apply_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}/files` | `api_v1_admin_makerspaces_card_photo_batches_files_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}/items/{item_id}` | `api_v1_admin_makerspaces_card_photo_batches_items_partial_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-templates` | `api_v1_admin_makerspaces_card_templates_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/card-templates` | `api_v1_admin_makerspaces_card_templates_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/card-templates/builtin/{key}/{theme}` | `api_v1_admin_makerspaces_card_templates_builtin_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/card-templates/import` | `api_v1_admin_makerspaces_card_templates_import_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/community-policy` | `api_v1_admin_makerspaces_community_policy_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/community-policy` | `api_v1_admin_makerspaces_community_policy_partial_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/day-pass-products` | `api_v1_admin_makerspaces_day_pass_products_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/day-pass-products` | `api_v1_admin_makerspaces_day_pass_products_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/day-pass-products/{product_id}` | `api_v1_admin_makerspaces_day_pass_products_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/day-pass-products/{product_id}/archive` | `api_v1_admin_makerspaces_day_pass_products_archive_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/eligibility` | `api_v1_admin_makerspaces_eligibility_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/eligibility/{area}` | `api_v1_admin_makerspaces_eligibility_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/erasure-requests` | `api_v1_admin_makerspaces_erasure_requests_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-categories/` | `api_v1_admin_makerspaces_event_categories_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-categories/` | `api_v1_admin_makerspaces_event_categories_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/event-categories/{id}/` | `api_v1_admin_makerspaces_event_categories_partial_update` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/event-categories/{id}/` | `api_v1_admin_makerspaces_event_categories_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-certificate-library/` | `api_v1_admin_makerspaces_event_certificate_library_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-certificate-library/` | `api_v1_admin_makerspaces_event_certificate_library_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-certificate-library/from-event/` | `api_v1_admin_makerspaces_event_certificate_library_from_event_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/` | `api_v1_admin_makerspaces_event_certificate_library_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/` | `api_v1_admin_makerspaces_event_certificate_library_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/artwork/` | `api_v1_admin_makerspaces_event_certificate_library_artwork_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/artwork/{artwork_id}/finalize/` | `api_v1_admin_makerspaces_event_certificate_library_artwork_finalize_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/copy-to-event/` | `api_v1_admin_makerspaces_event_certificate_library_copy_to_event_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/revisions/` | `api_v1_admin_makerspaces_event_certificate_library_revisions_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-certificate-library/{template_id}/revisions/{revision_id}/` | `api_v1_admin_makerspaces_event_certificate_library_revisions_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-collaborations/` | `api_v1_admin_makerspaces_event_collaborations_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-payouts/` | `api_v1_admin_makerspaces_event_payouts_list` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/event-payouts/attachments/{asset_id}/download/` | `api_v1_admin_makerspaces_event_payouts_attachments_download_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/event-payouts/dashboard/` | `api_v1_admin_makerspaces_event_payouts_dashboard_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/entries/{entry_id}/amend/` | `api_v1_admin_makerspaces_event_payouts_entries_amend_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/exports/` | `api_v1_admin_makerspaces_event_payouts_exports_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/event-payouts/exports/{batch_id}/download/` | `api_v1_admin_makerspaces_event_payouts_exports_download_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/` | `api_v1_admin_makerspaces_event_payouts_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/acknowledge-eligibility/` | `api_v1_admin_makerspaces_event_payouts_acknowledge_eligibility_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/cancel/` | `api_v1_admin_makerspaces_event_payouts_cancel_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/hold/` | `api_v1_admin_makerspaces_event_payouts_hold_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/payee/request-correction/` | `api_v1_admin_makerspaces_event_payouts_payee_request_correction_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/payee/reveal/` | `api_v1_admin_makerspaces_event_payouts_payee_reveal_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/payee/verify/` | `api_v1_admin_makerspaces_event_payouts_payee_verify_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/record/` | `api_v1_admin_makerspaces_event_payouts_record_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/event-payouts/{obligation_id}/release-hold/` | `api_v1_admin_makerspaces_event_payouts_release_hold_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/event-series-collaborations/` | `api_v1_admin_makerspaces_event_series_collaborations_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/event-series/` | `api_v1_admin_makerspaces_event_series_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/event-series/` | `api_v1_admin_makerspaces_event_series_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/events/` | `api_v1_admin_makerspaces_events_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/events/` | `api_v1_admin_makerspaces_events_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/events/embed-policy/` | `api_v1_admin_makerspaces_events_embed_policy_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/events/embed-policy/` | `api_v1_admin_makerspaces_events_embed_policy_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/events/report-switches/` | `api_v1_admin_makerspaces_events_report_switches_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/events/report-switches/` | `api_v1_admin_makerspaces_events_report_switches_partial_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/events/{event_id}/induction` | `api_v1_admin_makerspaces_events_induction_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/events/{event_id}/induction` | `api_v1_admin_makerspaces_events_induction_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/events/{event_id}/induction/grant` | `api_v1_admin_makerspaces_events_induction_grant_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/evidence-retention` | `api_v1_admin_makerspaces_evidence_retention_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/evidence-retention` | `api_v1_admin_makerspaces_evidence_retention_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/evidence-retention/preview` | `api_v1_admin_makerspaces_evidence_retention_preview_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/financial-year` | `api_v1_admin_makerspaces_financial_year_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/financial-year` | `api_v1_admin_makerspaces_financial_year_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/grafana` | `api_v1_admin_makerspaces_grafana_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/grafana/bundle` | `api_v1_admin_makerspaces_grafana_bundle_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/grafana/connection` | `api_v1_admin_makerspaces_grafana_connection_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/grafana/connection` | `api_v1_admin_makerspaces_grafana_connection_partial_update` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/grafana/dashboards/{uid}/embed` | `api_v1_admin_makerspaces_grafana_dashboards_embed_retrieve` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/grafana/dashboards/{uid}/render` | `api_v1_admin_makerspaces_grafana_dashboards_render_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/grafana/test` | `api_v1_admin_makerspaces_grafana_test_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/grafana/token` | `api_v1_admin_makerspaces_grafana_token_create` | ok | H S |
| DELETE | `/admin/makerspaces/{makerspace_id}/grafana/token` | `api_v1_admin_makerspaces_grafana_token_destroy` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/grouping-dimensions` | `api_v1_admin_makerspaces_grouping_dimensions_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/grouping-dimensions` | `api_v1_admin_makerspaces_grouping_dimensions_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/grouping-dimensions/{id}` | `api_v1_admin_makerspaces_grouping_dimensions_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/grouping-dimensions/{id}/archive` | `api_v1_admin_makerspaces_grouping_dimensions_archive_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/grouping-dimensions/{id}/restore` | `api_v1_admin_makerspaces_grouping_dimensions_restore_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/grouping-dimensions/{id}/values` | `api_v1_admin_makerspaces_grouping_dimensions_values_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/grouping-values/{id}` | `api_v1_admin_makerspaces_grouping_values_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/grouping-values/{id}/archive` | `api_v1_admin_makerspaces_grouping_values_archive_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/grouping-values/{id}/restore` | `api_v1_admin_makerspaces_grouping_values_restore_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guardian-consents/{consent_id}/revoke` | `api_v1_admin_makerspaces_guardian_consents_revoke_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/guardian-terms` | `api_v1_admin_makerspaces_guardian_terms_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guardian-terms` | `api_v1_admin_makerspaces_guardian_terms_create` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/guest-pass-policy` | `api_v1_admin_makerspaces_guest_pass_policy_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/guest-pass-policy` | `api_v1_admin_makerspaces_guest_pass_policy_partial_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/guest-passes` | `api_v1_admin_makerspaces_guest_passes_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guest-passes` | `api_v1_admin_makerspaces_guest_passes_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/guest-passes/invitations` | `api_v1_admin_makerspaces_guest_passes_invitations_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guest-passes/invitations/{invitation_id}/withdraw` | `api_v1_admin_makerspaces_guest_passes_invitations_withdraw_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guest-passes/scan` | `api_v1_admin_makerspaces_guest_passes_scan_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guest-passes/sell` | `api_v1_admin_makerspaces_guest_passes_sell_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guest-passes/{pass_id}/revoke` | `api_v1_admin_makerspaces_guest_passes_revoke_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/guest-passes/{pass_id}/waiver` | `api_v1_admin_makerspaces_guest_passes_waiver_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/hosting-invitations` | `api_v1_admin_makerspaces_hosting_invitations_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/hosting-invitations` | `api_v1_admin_makerspaces_hosting_invitations_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/hosting-invitations/{id}/cancel` | `api_v1_admin_makerspaces_hosting_invitations_cancel_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/image-adapter` | `api_v1_admin_makerspaces_image_adapter_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/image-adapter` | `api_v1_admin_makerspaces_image_adapter_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/image-adapter/test` | `api_v1_admin_makerspaces_image_adapter_test_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/incidents` | `api_v1_admin_makerspaces_incidents_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/incidents` | `api_v1_admin_makerspaces_incidents_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/induction-events` | `api_v1_admin_makerspaces_induction_events_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/invitation-requests` | `api_v1_admin_makerspaces_invitation_requests_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/issues` | `api_v1_admin_makerspaces_issues_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/issues` | `api_v1_admin_makerspaces_issues_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/issues/photos` | `api_v1_admin_makerspaces_issues_photos_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/join-requests/bulk-decide` | `api_v1_admin_makerspaces_join_requests_bulk_decide_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/join-requests/{id}/hold` | `api_v1_admin_makerspaces_join_requests_hold_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/join-requests/{id}/request-changes` | `api_v1_admin_makerspaces_join_requests_request_changes_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/join-requests/{id}/unhold` | `api_v1_admin_makerspaces_join_requests_unhold_create` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/lost-found` | `api_v1_admin_makerspaces_lost_found_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/lost-found` | `api_v1_admin_makerspaces_lost_found_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/lost-found/{id}` | `api_v1_admin_makerspaces_lost_found_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/lost-found/{id}/claim` | `api_v1_admin_makerspaces_lost_found_claim_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/lost-found/{id}/claim/decline` | `api_v1_admin_makerspaces_lost_found_claim_decline_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/lost-found/{id}/dispose` | `api_v1_admin_makerspaces_lost_found_dispose_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-access` | `api_v1_admin_makerspaces_machine_access_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-access` | `api_v1_admin_makerspaces_machine_access_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-access/candidates` | `api_v1_admin_makerspaces_machine_access_candidates_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-bookings` | `api_v1_admin_makerspaces_machine_bookings_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-jobs/{id}/consumables` | `api_v1_admin_makerspaces_machine_jobs_consumables_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-jobs/{id}/consumables` | `api_v1_admin_makerspaces_machine_jobs_consumables_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-materials` | `api_v1_admin_makerspaces_machine_materials_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-materials` | `api_v1_admin_makerspaces_machine_materials_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-materials/{id}` | `api_v1_admin_makerspaces_machine_materials_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/machine-materials/{id}` | `api_v1_admin_makerspaces_machine_materials_partial_update` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/machine-materials/{id}` | `api_v1_admin_makerspaces_machine_materials_destroy` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-service/batches` | `api_v1_admin_makerspaces_machine_service_batches_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-service/board` | `api_v1_admin_makerspaces_machine_service_board_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-service/consumable-pools` | `api_v1_admin_makerspaces_machine_service_consumable_pools_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-service/consumable-pools` | `api_v1_admin_makerspaces_machine_service_consumable_pools_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-service/public-printer-queue` | `api_v1_admin_makerspaces_machine_service_public_printer_queue_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-service/public-printer-queue` | `api_v1_admin_makerspaces_machine_service_public_printer_queue_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-service/requests` | `api_v1_admin_makerspaces_machine_service_requests_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-service/requests` | `api_v1_admin_makerspaces_machine_service_requests_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-service/typed-manual-usage` | `api_v1_admin_makerspaces_machine_service_typed_manual_usage_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-service/typed-manual-usage` | `api_v1_admin_makerspaces_machine_service_typed_manual_usage_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-sessions` | `api_v1_admin_makerspaces_machine_sessions_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-sessions` | `api_v1_admin_makerspaces_machine_sessions_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-type-templates` | `api_v1_admin_makerspaces_machine_type_templates_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-type-templates` | `api_v1_admin_makerspaces_machine_type_templates_create` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/machine-type-templates/{key}` | `api_v1_admin_makerspaces_machine_type_templates_destroy` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-type-templates/{key}/apply` | `api_v1_admin_makerspaces_machine_type_templates_apply_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumable-stock` | `api_v1_admin_makerspaces_machine_types_consumable_stock_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables` | `api_v1_admin_makerspaces_machine_types_consumables_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables` | `api_v1_admin_makerspaces_machine_types_consumables_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables/{id}` | `api_v1_admin_makerspaces_machine_types_consumables_partial_update` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables/{id}` | `api_v1_admin_makerspaces_machine_types_consumables_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents` | `api_v1_admin_makerspaces_machine_types_documents_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents` | `api_v1_admin_makerspaces_machine_types_documents_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents/presign` | `api_v1_admin_makerspaces_machine_types_documents_presign_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents/{id}` | `api_v1_admin_makerspaces_machine_types_documents_retrieve` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents/{id}` | `api_v1_admin_makerspaces_machine_types_documents_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/intake` | `api_v1_admin_makerspaces_machine_types_intake_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/intake` | `api_v1_admin_makerspaces_machine_types_intake_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/job-settings` | `api_v1_admin_makerspaces_machine_types_job_settings_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/job-settings` | `api_v1_admin_makerspaces_machine_types_job_settings_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/session-settings` | `api_v1_admin_makerspaces_machine_types_session_settings_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/session-settings` | `api_v1_admin_makerspaces_machine_types_session_settings_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/setup` | `api_v1_admin_makerspaces_machine_types_setup_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/setup` | `api_v1_admin_makerspaces_machine_types_setup_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/setup/apply-booking-defaults` | `api_v1_admin_makerspaces_machine_types_setup_apply_booking_defaults_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machines/{machine_id}/maintenance/logs/` | `api_v1_admin_makerspaces_machines_maintenance_logs_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machines/{machine_id}/maintenance/logs/` | `api_v1_admin_makerspaces_machines_maintenance_logs_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/machines/{machine_id}/maintenance/schedules/` | `api_v1_admin_makerspaces_machines_maintenance_schedules_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/machines/{machine_id}/maintenance/schedules/` | `api_v1_admin_makerspaces_machines_maintenance_schedules_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/maintenance/feed` | `api_v1_admin_makerspaces_maintenance_feed_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/maintenance/feed` | `api_v1_admin_makerspaces_maintenance_feed_create` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/maintenance/feed` | `api_v1_admin_makerspaces_maintenance_feed_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/maintenance/feed/{raw_token}.ics` | `api_v1_admin_makerspaces_maintenance_feed_.ics_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-card-jobs` | `api_v1_admin_makerspaces_member_card_jobs_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-card-jobs` | `api_v1_admin_makerspaces_member_card_jobs_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-card-jobs/preview` | `api_v1_admin_makerspaces_member_card_jobs_preview_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-card-settings` | `api_v1_admin_makerspaces_member_card_settings_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/member-card-settings` | `api_v1_admin_makerspaces_member_card_settings_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-card-template` | `api_v1_admin_makerspaces_member_card_template_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/member-card-template` | `api_v1_admin_makerspaces_member_card_template_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-cards` | `api_v1_admin_makerspaces_member_cards_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-cards.pdf` | `api_v1_admin_makerspaces_member_cards.pdf_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-cards/presence-check-in` | `api_v1_admin_makerspaces_member_cards_presence_check_in_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-cards/resolve` | `api_v1_admin_makerspaces_member_cards_resolve_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-cards/{membership_id}/issue` | `api_v1_admin_makerspaces_member_cards_issue_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-claim-codes` | `api_v1_admin_makerspaces_member_claim_codes_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-claim-codes` | `api_v1_admin_makerspaces_member_claim_codes_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-claim-codes/{claim_id}/revoke` | `api_v1_admin_makerspaces_member_claim_codes_revoke_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-import-reviews` | `api_v1_admin_makerspaces_member_import_reviews_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-import-reviews/{imported_id}/approve` | `api_v1_admin_makerspaces_member_import_reviews_approve_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-import-reviews/{imported_id}/reject` | `api_v1_admin_makerspaces_member_import_reviews_reject_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-register` | `api_v1_admin_makerspaces_member_register_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-register/bulk` | `api_v1_admin_makerspaces_member_register_bulk_create` | ok | H S |
| PUT | `/admin/makerspaces/{makerspace_id}/member-unit-levels` | `api_v1_admin_makerspaces_member_unit_levels_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-units` | `api_v1_admin_makerspaces_member_units_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-units` | `api_v1_admin_makerspaces_member_units_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/member-units/{id}` | `api_v1_admin_makerspaces_member_units_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/member-units/{id}` | `api_v1_admin_makerspaces_member_units_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-units/{id}/archive` | `api_v1_admin_makerspaces_member_units_archive_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-units/{id}/move` | `api_v1_admin_makerspaces_member_units_move_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/member-units/{id}/restore` | `api_v1_admin_makerspaces_member_units_restore_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/members/import/apply` | `api_v1_admin_makerspaces_members_import_apply_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/members/import/preview` | `api_v1_admin_makerspaces_members_import_preview_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/members/imported` | `api_v1_admin_makerspaces_members_imported_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/members/{user_id}/activity` | `api_v1_admin_makerspaces_members_activity_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/members/{user_id}/data-export` | `api_v1_admin_makerspaces_members_data_export_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/members/{user_id}/data-export` | `api_v1_admin_makerspaces_members_data_export_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/members/{user_id}/data-export/{job_id}/download` | `api_v1_admin_makerspaces_members_data_export_download_create` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/members/{user_id}/erasure-request` | `api_v1_admin_makerspaces_members_erasure_request_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/members/{user_id}/events/` | `api_v1_admin_makerspaces_members_events_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-admission` | `api_v1_admin_makerspaces_membership_admission_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/membership-admission` | `api_v1_admin_makerspaces_membership_admission_partial_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-invite-links` | `api_v1_admin_makerspaces_membership_invite_links_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/membership-invite-links` | `api_v1_admin_makerspaces_membership_invite_links_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-pauses` | `api_v1_admin_makerspaces_membership_pauses_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-plans` | `api_v1_admin_makerspaces_membership_plans_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/membership-plans` | `api_v1_admin_makerspaces_membership_plans_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-plans/{plan_id}/units` | `api_v1_admin_makerspaces_membership_plans_units_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/membership-plans/{plan_id}/units` | `api_v1_admin_makerspaces_membership_plans_units_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-summary` | `api_v1_admin_makerspaces_membership_summary_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/membership-summary` | `api_v1_admin_makerspaces_membership_summary_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/membership-titles` | `api_v1_admin_makerspaces_membership_titles_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/membership-titles` | `api_v1_admin_makerspaces_membership_titles_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/memberships` | `api_v1_admin_makerspaces_memberships_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/memberships` | `api_v1_admin_makerspaces_memberships_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/memberships/{id}/pause` | `api_v1_admin_makerspaces_memberships_pause_create` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/memberships/{id}/pause` | `api_v1_admin_makerspaces_memberships_pause_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/groupings` | `api_v1_admin_makerspaces_memberships_groupings_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/groupings` | `api_v1_admin_makerspaces_memberships_groupings_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/machine-scope` | `api_v1_admin_makerspaces_memberships_machine_scope_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/machine-scope` | `api_v1_admin_makerspaces_memberships_machine_scope_update` | ok | H S |
| PATCH | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/role` | `api_v1_admin_makerspaces_memberships_role_partial_update` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/unit` | `api_v1_admin_makerspaces_memberships_unit_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/unit` | `api_v1_admin_makerspaces_memberships_unit_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/metabase` | `api_v1_admin_makerspaces_metabase_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/metabase/connection` | `api_v1_admin_makerspaces_metabase_connection_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/metabase/connection` | `api_v1_admin_makerspaces_metabase_connection_partial_update` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/metabase/dashboards/{dashboard_id}/embed` | `api_v1_admin_makerspaces_metabase_dashboards_embed_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/makerspaces/{makerspace_id}/metabase/login` | `api_v1_admin_makerspaces_metabase_login_create` | web-only | 403 `full_session_required`: browser only |
| DELETE | `/admin/makerspaces/{makerspace_id}/metabase/login` | `api_v1_admin_makerspaces_metabase_login_destroy` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/metabase/login/rotate` | `api_v1_admin_makerspaces_metabase_login_rotate_create` | web-only | 403 `full_session_required`: browser only |
| GET | `/admin/makerspaces/{makerspace_id}/minors` | `api_v1_admin_makerspaces_minors_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/minors` | `api_v1_admin_makerspaces_minors_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/clear` | `api_v1_admin_makerspaces_minors_clear_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/consents` | `api_v1_admin_makerspaces_minors_consents_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/consents` | `api_v1_admin_makerspaces_minors_consents_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/guardian-link` | `api_v1_admin_makerspaces_minors_guardian_link_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/my-jobs` | `api_v1_admin_makerspaces_my_jobs_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/my-maintenance` | `api_v1_admin_makerspaces_my_maintenance_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/pii-access` | `api_v1_admin_makerspaces_pii_access_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/pii-access` | `api_v1_admin_makerspaces_pii_access_create` | ok | H S |
| DELETE | `/admin/makerspaces/{makerspace_id}/pii-access` | `api_v1_admin_makerspaces_pii_access_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quiz-attempts/{id}` | `api_v1_admin_makerspaces_quiz_attempts_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/quiz-attempts/{id}/grade` | `api_v1_admin_makerspaces_quiz_attempts_grade_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes` | `api_v1_admin_makerspaces_quizzes_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/quizzes` | `api_v1_admin_makerspaces_quizzes_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/quizzes/preview` | `api_v1_admin_makerspaces_quizzes_preview_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes/{id}` | `api_v1_admin_makerspaces_quizzes_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/quizzes/{id}` | `api_v1_admin_makerspaces_quizzes_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/archive` | `api_v1_admin_makerspaces_quizzes_archive_create` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/archive` | `api_v1_admin_makerspaces_quizzes_archive_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/attempts` | `api_v1_admin_makerspaces_quizzes_attempts_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/attempts/export` | `api_v1_admin_makerspaces_quizzes_attempts_export_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/results` | `api_v1_admin_makerspaces_quizzes_results_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/versions` | `api_v1_admin_makerspaces_quizzes_versions_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/quizzes/{id}/versions/diff` | `api_v1_admin_makerspaces_quizzes_versions_diff_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/refund-cases/bulk/{decision}` | `api_v1_admin_makerspaces_refund_cases_bulk_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/refund-cases/{case_id}/membership-suggestion` | `api_v1_admin_makerspaces_refund_cases_membership_suggestion_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/renewal-reminders` | `api_v1_admin_makerspaces_renewal_reminders_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/renewal-worklist` | `api_v1_admin_makerspaces_renewal_worklist_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/report-schedules` | `api_v1_admin_makerspaces_report_schedules_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/report-schedules` | `api_v1_admin_makerspaces_report_schedules_create` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/requests/{request_id}/repairs` | `api_v1_admin_makerspaces_requests_repairs_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/requests/{request_id}/repairs` | `api_v1_admin_makerspaces_requests_repairs_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/roles` | `api_v1_admin_makerspaces_roles_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/room-outages` | `api_v1_admin_makerspaces_room_outages_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/room-outages/impact` | `api_v1_admin_makerspaces_room_outages_impact_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/saved-report-views` | `api_v1_admin_makerspaces_saved_report_views_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/saved-report-views` | `api_v1_admin_makerspaces_saved_report_views_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/saved-report-views/{id}` | `api_v1_admin_makerspaces_saved_report_views_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/saved-report-views/{id}` | `api_v1_admin_makerspaces_saved_report_views_partial_update` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/saved-report-views/{id}` | `api_v1_admin_makerspaces_saved_report_views_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/saved-views` | `api_v1_admin_makerspaces_saved_views_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/saved-views` | `api_v1_admin_makerspaces_saved_views_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/saved-views/{id}` | `api_v1_admin_makerspaces_saved_views_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/saved-views/{id}` | `api_v1_admin_makerspaces_saved_views_partial_update` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/saved-views/{id}` | `api_v1_admin_makerspaces_saved_views_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/security-settings` | `api_v1_admin_makerspaces_security_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/security-settings` | `api_v1_admin_makerspaces_security_settings_partial_update` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/security/key-events` | `api_v1_admin_makerspaces_security_key_events_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/service-state` | `api_v1_admin_makerspaces_service_state_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/service-state` | `api_v1_admin_makerspaces_service_state_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/cash-sessions/` | `api_v1_admin_makerspaces_shop_cash_sessions_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/shop/cash-sessions/` | `api_v1_admin_makerspaces_shop_cash_sessions_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/event-offers/` | `api_v1_admin_makerspaces_shop_event_offers_list` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/shop/event-offers/{event_id}/` | `api_v1_admin_makerspaces_shop_event_offers_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/members/` | `api_v1_admin_makerspaces_shop_members_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/movements/` | `api_v1_admin_makerspaces_shop_movements_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/orders/` | `api_v1_admin_makerspaces_shop_orders_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/shop/pos/quote/` | `api_v1_admin_makerspaces_shop_pos_quote_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/shop/pos/sale/` | `api_v1_admin_makerspaces_shop_pos_sale_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/products/` | `api_v1_admin_makerspaces_shop_products_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/shop/products/` | `api_v1_admin_makerspaces_shop_products_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/report/` | `api_v1_admin_makerspaces_shop_report_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/shop/settings/` | `api_v1_admin_makerspaces_shop_settings_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/shop/settings/` | `api_v1_admin_makerspaces_shop_settings_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/showcase/hides` | `api_v1_admin_makerspaces_showcase_hides_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/showcase/hides/{id}` | `api_v1_admin_makerspaces_showcase_hides_retrieve` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/showcase/hides/{id}` | `api_v1_admin_makerspaces_showcase_hides_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/showcase/projects` | `api_v1_admin_makerspaces_showcase_projects_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/showcase/skills` | `api_v1_admin_makerspaces_showcase_skills_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/smart-groups` | `api_v1_admin_makerspaces_smart_groups_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/smart-groups` | `api_v1_admin_makerspaces_smart_groups_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/smart-groups/questions` | `api_v1_admin_makerspaces_smart_groups_questions_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/smart-groups/{id}` | `api_v1_admin_makerspaces_smart_groups_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/smart-groups/{id}` | `api_v1_admin_makerspaces_smart_groups_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/smart-groups/{id}/archive` | `api_v1_admin_makerspaces_smart_groups_archive_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/smart-groups/{id}/preview` | `api_v1_admin_makerspaces_smart_groups_preview_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/smart-groups/{id}/restore` | `api_v1_admin_makerspaces_smart_groups_restore_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/space-notices` | `api_v1_admin_makerspaces_space_notices_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/space-notices` | `api_v1_admin_makerspaces_space_notices_create` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/space-notices/{id}` | `api_v1_admin_makerspaces_space_notices_partial_update` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/space-notices/{id}` | `api_v1_admin_makerspaces_space_notices_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/space-notices/{id}/image` | `api_v1_admin_makerspaces_space_notices_image_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/space-notices/{id}/image` | `api_v1_admin_makerspaces_space_notices_image_create` | ok | H |
| DELETE | `/admin/makerspaces/{makerspace_id}/space-notices/{id}/image` | `api_v1_admin_makerspaces_space_notices_image_destroy` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/spaces/` | `api_v1_admin_makerspaces_spaces_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/spaces/` | `api_v1_admin_makerspaces_spaces_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/staff-card-design` | `api_v1_admin_makerspaces_staff_card_design_retrieve` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/staff-card-jobs` | `api_v1_admin_makerspaces_staff_card_jobs_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/staff-card-jobs` | `api_v1_admin_makerspaces_staff_card_jobs_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/staff-card-jobs/preview` | `api_v1_admin_makerspaces_staff_card_jobs_preview_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/staff-cards` | `api_v1_admin_makerspaces_staff_cards_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/staff-cards` | `api_v1_admin_makerspaces_staff_cards_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/staff-cards/bulk-issue` | `api_v1_admin_makerspaces_staff_cards_bulk_issue_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/staff-cards/settings` | `api_v1_admin_makerspaces_staff_cards_settings_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/staff-cards/settings` | `api_v1_admin_makerspaces_staff_cards_settings_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/staff-invitations` | `api_v1_admin_makerspaces_staff_invitations_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/staff-invitations/{invitation_id}/resend` | `api_v1_admin_makerspaces_staff_invitations_resend_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/staff-invitations/{invitation_id}/revoke` | `api_v1_admin_makerspaces_staff_invitations_revoke_create` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/staff-roles/` | `api_v1_admin_makerspaces_staff_roles_retrieve` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/staff-roles/` | `api_v1_admin_makerspaces_staff_roles_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/staff-roles/bulk-invite/` | `api_v1_admin_makerspaces_staff_roles_bulk_invite_create` | ok | H S |
| PATCH | `/admin/makerspaces/{makerspace_id}/staff-roles/{membership_id}/` | `api_v1_admin_makerspaces_staff_roles_partial_update` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/staff-roles/{membership_id}/mfa-reset` | `api_v1_admin_makerspaces_staff_roles_mfa_reset_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/staff-roles/{membership_id}/restore/` | `api_v1_admin_makerspaces_staff_roles_restore_create` | ok | H S |
| POST | `/admin/makerspaces/{makerspace_id}/staff-roles/{membership_id}/revoke/` | `api_v1_admin_makerspaces_staff_roles_revoke_create` | ok | H S |
| GET | `/admin/makerspaces/{makerspace_id}/staff/{membership_id}/grouping-scope` | `api_v1_admin_makerspaces_staff_grouping_scope_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/staff/{membership_id}/grouping-scope` | `api_v1_admin_makerspaces_staff_grouping_scope_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/staff/{membership_id}/unit-scope` | `api_v1_admin_makerspaces_staff_unit_scope_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/staff/{membership_id}/unit-scope` | `api_v1_admin_makerspaces_staff_unit_scope_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/subject-maintenance` | `api_v1_admin_makerspaces_subject_maintenance_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/subject-maintenance` | `api_v1_admin_makerspaces_subject_maintenance_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/technician-defaults` | `api_v1_admin_makerspaces_technician_defaults_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/technician-defaults` | `api_v1_admin_makerspaces_technician_defaults_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/technicians` | `api_v1_admin_makerspaces_technicians_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/technicians` | `api_v1_admin_makerspaces_technicians_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/technicians/candidates` | `api_v1_admin_makerspaces_technicians_candidates_list` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/telemetry` | `api_v1_admin_makerspaces_telemetry_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/telemetry` | `api_v1_admin_makerspaces_telemetry_partial_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/uploads/evidence-url` | `api_v1_admin_makerspaces_uploads_evidence_url_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/volunteer-credits` | `api_v1_admin_makerspaces_volunteer_credits_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/volunteer-credits/{credit_id}/void` | `api_v1_admin_makerspaces_volunteer_credits_void_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_admin_makerspaces_volunteer_hours_list` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_admin_makerspaces_volunteer_hours_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/volunteer-hours/import-event-shifts` | `api_v1_admin_makerspaces_volunteer_hours_import_event_shifts_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/volunteer-hours/{entry_id}/decide` | `api_v1_admin_makerspaces_volunteer_hours_decide_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/waiver` | `api_v1_admin_makerspaces_waiver_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/waiver` | `api_v1_admin_makerspaces_waiver_update` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/walk-in-files` | `api_v1_admin_makerspaces_walk_in_files_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/walk-in-files/complete` | `api_v1_admin_makerspaces_walk_in_files_complete_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/walk-in-members` | `api_v1_admin_makerspaces_walk_in_members_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/walk-in-members` | `api_v1_admin_makerspaces_walk_in_members_create` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/walk-in-members/{user_id}/account-link` | `api_v1_admin_makerspaces_walk_in_members_account_link_create` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/wallet-credentials` | `api_v1_admin_makerspaces_wallet_credentials_retrieve` | ok | H |
| PATCH | `/admin/makerspaces/{makerspace_id}/wallet-credentials` | `api_v1_admin_makerspaces_wallet_credentials_partial_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/website-embed-origins/` | `api_v1_admin_makerspaces_website_embed_origins_retrieve` | ok | H |
| PUT | `/admin/makerspaces/{makerspace_id}/website-embed-origins/` | `api_v1_admin_makerspaces_website_embed_origins_update` | ok | H |
| GET | `/admin/makerspaces/{makerspace_id}/work-orders` | `api_v1_admin_makerspaces_work_orders_retrieve` | ok | H |
| POST | `/admin/makerspaces/{makerspace_id}/work-orders` | `api_v1_admin_makerspaces_work_orders_create` | ok | H |
| GET | `/admin/member-cards/{id}/download` | `api_v1_admin_member_cards_download_retrieve` | ok | H |
| POST | `/admin/member-cards/{id}/email` | `api_v1_admin_member_cards_email_create` | ok | H |
| POST | `/admin/member-cards/{id}/photo` | `api_v1_admin_member_cards_photo_create` | ok | H |
| PUT | `/admin/member-cards/{id}/photo` | `api_v1_admin_member_cards_photo_update` | ok | H |
| GET | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_retrieve` | ok | H |
| POST | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_create` | ok | H |
| PATCH | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_partial_update` | ok | H |
| DELETE | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_destroy` | ok | H |
| POST | `/admin/member-cards/{id}/photo-request` | `api_v1_admin_member_cards_photo_request_create` | ok | H |
| GET | `/admin/member-cards/{id}/photo-review` | `api_v1_admin_member_cards_photo_review_retrieve` | ok | H |
| POST | `/admin/member-cards/{id}/photo-review` | `api_v1_admin_member_cards_photo_review_create` | ok | H |
| GET | `/admin/member-cards/{id}/print-face` | `api_v1_admin_member_cards_print_face_retrieve` | ok | H |
| POST | `/admin/member-cards/{id}/print-face` | `api_v1_admin_member_cards_print_face_create` | ok | H |
| POST | `/admin/member-cards/{id}/print.pdf` | `api_v1_admin_member_cards_print.pdf_create` | ok | H |
| POST | `/admin/member-cards/{id}/reissue` | `api_v1_admin_member_cards_reissue_create` | ok | H |
| POST | `/admin/member-cards/{id}/revoke` | `api_v1_admin_member_cards_revoke_create` | ok | H |
| POST | `/admin/membership-invite-links/{id}/revoke` | `api_v1_admin_membership_invite_links_revoke_create` | ok | H |
| PATCH | `/admin/membership-plans/{id}` | `api_v1_admin_membership_plans_partial_update` | ok | H |
| POST | `/admin/membership-plans/{id}/archive` | `api_v1_admin_membership_plans_archive_create` | ok | H |
| DELETE | `/admin/membership-plans/{id}/archive` | `api_v1_admin_membership_plans_archive_destroy` | ok | H |
| GET | `/admin/membership-requests` | `api_v1_admin_membership_requests_retrieve` | ok | H? |
| POST | `/admin/membership-requests/{id}/approve` | `api_v1_admin_membership_requests_approve_create` | ok | H S |
| GET | `/admin/membership-requests/{id}/files/{asset_id}` | `api_v1_admin_membership_requests_files_retrieve` | ok | H |
| GET | `/admin/membership-requests/{id}/private-answers` | `api_v1_admin_membership_requests_private_answers_retrieve` | web-only | 403 `full_session_required`: browser only |
| POST | `/admin/membership-requests/{id}/revoke` | `api_v1_admin_membership_requests_revoke_create` | ok | H S |
| POST | `/admin/membership-terms/{id}/approve-renewal` | `api_v1_admin_membership_terms_approve_renewal_create` | ok | H |
| POST | `/admin/membership-terms/{id}/cancel` | `api_v1_admin_membership_terms_cancel_create` | ok | H |
| PATCH | `/admin/membership-titles/{id}` | `api_v1_admin_membership_titles_partial_update` | ok | H |
| DELETE | `/admin/membership-titles/{id}` | `api_v1_admin_membership_titles_destroy` | ok | H |
| GET | `/admin/memberships` | `api_v1_admin_memberships_retrieve` | ok | H? |
| DELETE | `/admin/memberships/{id}` | `api_v1_admin_memberships_destroy` | ok | H S |
| PATCH | `/admin/memberships/{id}/capabilities` | `api_v1_admin_memberships_capabilities_partial_update` | ok | H |
| GET | `/admin/memberships/{id}/consents` | `api_v1_admin_memberships_consents_list` | ok | H |
| POST | `/admin/memberships/{id}/extend` | `api_v1_admin_memberships_extend_create` | ok | H |
| GET | `/admin/memberships/{id}/history` | `api_v1_admin_memberships_history_list` | ok | H |
| GET | `/admin/memberships/{id}/record` | `api_v1_admin_memberships_record_retrieve` | ok | H |
| PUT | `/admin/memberships/{id}/record` | `api_v1_admin_memberships_record_update` | ok | H |
| POST | `/admin/memberships/{id}/revoke` | `api_v1_admin_memberships_revoke_create` | ok | H S |
| PATCH | `/admin/memberships/{id}/role` | `api_v1_admin_memberships_role_partial_update` | ok | H S |
| GET | `/admin/memberships/{id}/terms` | `api_v1_admin_memberships_terms_list` | ok | H |
| POST | `/admin/memberships/{id}/terms` | `api_v1_admin_memberships_terms_create` | ok | H |
| GET | `/admin/memberships/{id}/titles` | `api_v1_admin_memberships_titles_list` | ok | H |
| POST | `/admin/memberships/{id}/titles` | `api_v1_admin_memberships_titles_create` | ok | H |
| DELETE | `/admin/memberships/{id}/titles/{title_id}` | `api_v1_admin_memberships_titles_destroy` | ok | H |
| POST | `/admin/memberships/{id}/unverify` | `api_v1_admin_memberships_unverify_create` | ok | H |
| POST | `/admin/memberships/{id}/verify` | `api_v1_admin_memberships_verify_create` | ok | H |
| POST | `/admin/memberships/{id}/waiver/witness` | `api_v1_admin_memberships_waiver_witness_create` | ok | H |
| GET | `/admin/my-application-reviews/` | `api_v1_admin_my_application_reviews_list` | web-only | event-role desk, web-only by decision 173 |
| PATCH | `/admin/oauth-apps/{id}` | `api_v1_admin_oauth_apps_partial_update` | ok | H S |
| DELETE | `/admin/oauth-apps/{id}` | `api_v1_admin_oauth_apps_destroy` | ok | H S |
| DELETE | `/admin/organization-invitations/{id}/` | `api_v1_admin_organization_invitations_destroy` | web-only | organization authority stays in the browser |
| GET | `/admin/organization-reviews/` | `api_v1_admin_organization_reviews_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/` | `admin_organizations_list` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/` | `api_v1_admin_organizations_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/directory/` | `api_v1_admin_organizations_directory_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/` | `admin_organizations_retrieve` | web-only | organization authority stays in the browser |
| PATCH | `/admin/organizations/{id}/` | `api_v1_admin_organizations_partial_update` | web-only | organization authority stays in the browser |
| DELETE | `/admin/organizations/{id}/` | `api_v1_admin_organizations_destroy` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/email-sender/` | `api_v1_admin_organizations_email_sender_retrieve` | web-only | organization authority stays in the browser |
| PUT | `/admin/organizations/{id}/email-sender/` | `api_v1_admin_organizations_email_sender_update` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/events/insights/` | `api_v1_admin_organizations_events_insights_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/hosting-invitations/` | `api_v1_admin_organizations_hosting_invitations_retrieve` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/hosting-invitations/` | `api_v1_admin_organizations_hosting_invitations_create` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/hosting-invitations/{invitation_id}/cancel` | `api_v1_admin_organizations_hosting_invitations_cancel_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/hours-bank/` | `api_v1_admin_organizations_hours_bank_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/hours-bank/{makerspace_id}/ledger/` | `api_v1_admin_organizations_hours_bank_ledger_retrieve` | ok | H |
| GET | `/admin/organizations/{id}/invitations/` | `api_v1_admin_organizations_invitations_retrieve` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/invitations/` | `api_v1_admin_organizations_invitations_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/member-rollup/` | `api_v1_admin_organizations_member_rollup_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/memberships/` | `api_v1_admin_organizations_memberships_retrieve` | web-only | organization authority stays in the browser |
| PATCH | `/admin/organizations/{id}/memberships/{membership_id}/` | `api_v1_admin_organizations_memberships_partial_update` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/public-page/` | `api_v1_admin_organizations_public_page_retrieve` | web-only | organization authority stays in the browser |
| PUT | `/admin/organizations/{id}/public-page/` | `api_v1_admin_organizations_public_page_update` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/public-page/assets/` | `api_v1_admin_organizations_public_page_assets_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/public-page/assets/{asset_id}/` | `api_v1_admin_organizations_public_page_assets_retrieve` | web-only | organization authority stays in the browser |
| DELETE | `/admin/organizations/{id}/public-page/assets/{asset_id}/` | `api_v1_admin_organizations_public_page_assets_destroy` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/public-page/handle-availability/` | `api_v1_admin_organizations_public_page_handle_availability_retrieve` | web-only | organization authority stays in the browser |
| PUT | `/admin/organizations/{id}/public-page/handle/` | `api_v1_admin_organizations_public_page_handle_update` | web-only | organization authority stays in the browser |
| DELETE | `/admin/organizations/{id}/public-page/handle/` | `api_v1_admin_organizations_public_page_handle_destroy` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/public-page/preview/` | `api_v1_admin_organizations_public_page_preview_create` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/public-page/publish/` | `api_v1_admin_organizations_public_page_publish_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/public-page/revisions/` | `api_v1_admin_organizations_public_page_revisions_retrieve` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/public-page/unpublish/` | `api_v1_admin_organizations_public_page_unpublish_create` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/resubmit/` | `api_v1_admin_organizations_resubmit_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{id}/review/` | `api_v1_admin_organizations_review_list` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{id}/review/` | `api_v1_admin_organizations_review_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{organization_id}/analytics/{report_key}` | `api_v1_admin_organizations_analytics_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{organization_id}/card-designs/member-cards` | `api_v1_admin_organizations_card_designs_member_cards_retrieve` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{organization_id}/card-designs/member-cards` | `api_v1_admin_organizations_card_designs_member_cards_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organizations/{organization_id}/id-programmes` | `api_v1_admin_organizations_id_programmes_list` | web-only | organization authority stays in the browser |
| POST | `/admin/organizations/{organization_id}/id-programmes` | `api_v1_admin_organizations_id_programmes_create` | web-only | organization authority stays in the browser |
| GET | `/admin/organized-events/` | `api_v1_admin_organized_events_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/organized-events/attendance/` | `api_v1_admin_organized_events_attendance_retrieve` | web-only | organization authority stays in the browser |
| GET | `/admin/printer-jobs/{id}` | `api_v1_admin_printer_jobs_retrieve` | ok | H |
| POST | `/admin/printer-jobs/{id}/apply` | `api_v1_admin_printer_jobs_apply_create` | ok | H |
| POST | `/admin/products/{id}/assets/generate` | `api_v1_admin_products_assets_generate_create` | ok | H |
| GET | `/admin/qr-print-batches/{id}` | `api_v1_admin_qr_print_batches_retrieve` | ok | H |
| GET | `/admin/qr-print-batches/{id}/download` | `api_v1_admin_qr_print_batches_download_retrieve` | ok | H |
| POST | `/admin/qr-print-batches/{id}/items` | `api_v1_admin_qr_print_batches_items_create` | ok | H |
| POST | `/admin/qr-print-batches/{id}/items/bulk` | `api_v1_admin_qr_print_batches_items_bulk_create` | ok | H |
| GET | `/admin/qr-print-batches/{id}/label-commands` | `api_v1_admin_qr_print_batches_label_commands_list` | ok | H |
| POST | `/admin/qr-print-batches/{id}/label-commands` | `api_v1_admin_qr_print_batches_label_commands_create` | ok | H |
| POST | `/admin/qr/boxes` | `api_v1_admin_qr_boxes_create` | ok | H |
| POST | `/admin/qr/containers` | `api_v1_admin_qr_containers_create` | ok | H |
| POST | `/admin/qr/external` | `api_v1_admin_qr_external_create` | ok | H |
| POST | `/admin/qr/resolve` | `api_v1_admin_qr_resolve_create` | ok | H |
| POST | `/admin/qr/scan` | `api_v1_admin_qr_scan_create` | ok | H |
| POST | `/admin/qr/tools` | `api_v1_admin_qr_tools_create` | ok | H |
| GET | `/admin/qr/{id}/print` | `api_v1_admin_qr_print_retrieve` | ok | H |
| POST | `/admin/qr/{id}/rebind-target` | `api_v1_admin_qr_rebind_target_create` | ok | H |
| POST | `/admin/qr/{id}/revoke` | `api_v1_admin_qr_revoke_create` | ok | H |
| PATCH | `/admin/report-schedules/{id}` | `api_v1_admin_report_schedules_partial_update` | ok | H S P |
| DELETE | `/admin/report-schedules/{id}` | `api_v1_admin_report_schedules_destroy` | ok | H S P |
| POST | `/admin/report-schedules/{id}/run-now` | `api_v1_admin_report_schedules_run_now_create` | ok | H P |
| POST | `/admin/report-schedules/{id}/take-over` | `api_v1_admin_report_schedules_take_over_create` | ok | H S P |
| POST | `/admin/requests/{id}/accept` | `api_v1_admin_requests_accept_create` | ok | H |
| POST | `/admin/requests/{id}/assign-box` | `api_v1_admin_requests_assign_box_create` | ok | H |
| POST | `/admin/requests/{id}/declare-lost` | `api_v1_admin_requests_declare_lost_create` | ok | H |
| GET | `/admin/requests/{id}/issue` | `api_v1_admin_requests_issue_retrieve` | ok | H |
| POST | `/admin/requests/{id}/issue` | `api_v1_admin_requests_issue_create` | ok | H |
| POST | `/admin/requests/{id}/reject` | `api_v1_admin_requests_reject_create` | ok | H |
| POST | `/admin/requests/{id}/return` | `api_v1_admin_requests_return_create` | ok | H |
| POST | `/admin/requests/{id}/return-due` | `api_v1_admin_requests_return_due_create` | ok | H |
| GET | `/admin/requests/{id}/timeline` | `api_v1_admin_requests_timeline_retrieve` | ok | H |
| GET | `/admin/search` | `api_v1_admin_search_retrieve` | ok | H? |
| GET | `/admin/shelf-checks/{id}` | `api_v1_admin_shelf_checks_retrieve` | ok | H |
| POST | `/admin/shop/cash-sessions/{id}/close/` | `api_v1_admin_shop_cash_sessions_close_create` | ok | H |
| POST | `/admin/shop/cash-sessions/{id}/confirm/` | `api_v1_admin_shop_cash_sessions_confirm_create` | ok | H |
| GET | `/admin/shop/orders/{id}/` | `api_v1_admin_shop_orders_retrieve` | ok | H |
| POST | `/admin/shop/orders/{id}/cancel/` | `api_v1_admin_shop_orders_cancel_create` | ok | H |
| POST | `/admin/shop/orders/{id}/collect/` | `api_v1_admin_shop_orders_collect_create` | ok | H |
| POST | `/admin/shop/orders/{id}/move-pickup-to-space/` | `api_v1_admin_shop_orders_move_pickup_to_space_create` | ok | H |
| POST | `/admin/shop/orders/{id}/ready/` | `api_v1_admin_shop_orders_ready_create` | ok | H |
| GET | `/admin/shop/orders/{id}/receipt/` | `api_v1_admin_shop_orders_receipt_retrieve` | ok | H |
| POST | `/admin/shop/orders/{id}/receipt/` | `api_v1_admin_shop_orders_receipt_create` | ok | H |
| POST | `/admin/shop/orders/{id}/returns/` | `api_v1_admin_shop_orders_returns_create` | ok | H |
| POST | `/admin/shop/orders/{id}/take-payment/` | `api_v1_admin_shop_orders_take_payment_create` | ok | H |
| GET | `/admin/shop/products/{id}/` | `api_v1_admin_shop_products_retrieve` | ok | H |
| PATCH | `/admin/shop/products/{id}/` | `api_v1_admin_shop_products_partial_update` | ok | H |
| DELETE | `/admin/shop/products/{id}/` | `api_v1_admin_shop_products_destroy` | ok | H |
| POST | `/admin/shop/products/{id}/image/` | `api_v1_admin_shop_products_image_create` | ok | H |
| PUT | `/admin/shop/products/{id}/image/` | `api_v1_admin_shop_products_image_update` | ok | H |
| DELETE | `/admin/shop/products/{id}/image/` | `api_v1_admin_shop_products_image_destroy` | ok | H |
| DELETE | `/admin/shop/variants/{id}/` | `api_v1_admin_shop_variants_destroy` | ok | H |
| POST | `/admin/shop/variants/{id}/stock/` | `api_v1_admin_shop_variants_stock_create` | ok | H |
| GET | `/admin/spaces/{id}/` | `api_v1_admin_spaces_retrieve` | ok | H |
| PATCH | `/admin/spaces/{id}/` | `api_v1_admin_spaces_partial_update` | ok | H |
| POST | `/admin/spaces/{id}/arrival/confirm/` | `api_v1_admin_spaces_arrival_confirm_create` | ok | H |
| POST | `/admin/spaces/{id}/arrival/resolve/` | `api_v1_admin_spaces_arrival_resolve_create` | ok | H |
| POST | `/admin/spaces/{id}/arrival/{booking_id}/depart/` | `api_v1_admin_spaces_arrival_depart_create` | ok | H |
| POST | `/admin/spaces/{id}/arrival/{booking_id}/pass/` | `api_v1_admin_spaces_arrival_pass_create` | ok | H |
| POST | `/admin/spaces/{id}/arrival/{booking_id}/reverse/` | `api_v1_admin_spaces_arrival_reverse_create` | ok | H |
| GET | `/admin/spaces/{id}/booking-rules/` | `api_v1_admin_spaces_booking_rules_retrieve` | ok | H |
| PATCH | `/admin/spaces/{id}/booking-rules/` | `api_v1_admin_spaces_booking_rules_partial_update` | ok | H |
| GET | `/admin/spaces/{id}/bookings/` | `api_v1_admin_spaces_bookings_retrieve` | ok | H |
| POST | `/admin/spaces/{id}/bookings/` | `api_v1_admin_spaces_bookings_create` | ok | H |
| GET | `/admin/spaces/{id}/bookings/availability/` | `api_v1_admin_spaces_bookings_availability_retrieve` | ok | H |
| POST | `/admin/spaces/{id}/bookings/quote/` | `api_v1_admin_spaces_bookings_quote_create` | ok | H |
| GET | `/admin/spaces/{id}/bookings/readiness/` | `api_v1_admin_spaces_bookings_readiness_retrieve` | ok | H |
| GET | `/admin/spaces/{id}/broadcasts/` | `api_v1_admin_spaces_broadcasts_retrieve` | ok | H |
| POST | `/admin/spaces/{id}/broadcasts/` | `api_v1_admin_spaces_broadcasts_create` | ok | H |
| POST | `/admin/spaces/{id}/broadcasts/{campaign_id}/cancel/` | `api_v1_admin_spaces_broadcasts_cancel_create` | ok | H |
| POST | `/admin/spaces/{id}/broadcasts/{campaign_id}/queue/` | `api_v1_admin_spaces_broadcasts_queue_create` | ok | H |
| POST | `/admin/spaces/{id}/clone/` | `api_v1_admin_spaces_clone_create` | ok | H |
| POST | `/admin/spaces/{id}/deactivate/` | `api_v1_admin_spaces_deactivate_create` | ok | H |
| GET | `/admin/spaces/{id}/eligible-members/` | `api_v1_admin_spaces_eligible_members_retrieve` | ok | H |
| DELETE | `/admin/spaces/{id}/image/` | `api_v1_admin_spaces_image_destroy` | ok | H |
| POST | `/admin/spaces/{id}/image/finalize/` | `api_v1_admin_spaces_image_finalize_create` | ok | H |
| POST | `/admin/spaces/{id}/image/presign/` | `api_v1_admin_spaces_image_presign_create` | ok | H |
| POST | `/admin/spaces/{id}/organization-bookings/` | `api_v1_admin_spaces_organization_bookings_create` | ok | H |
| GET | `/admin/spaces/{id}/organization-bookings/choices/` | `api_v1_admin_spaces_organization_bookings_choices_list` | ok | H |
| POST | `/admin/spaces/{id}/pass-preview/` | `api_v1_admin_spaces_pass_preview_create` | ok | H |
| GET | `/admin/spaces/{id}/pass-template/` | `api_v1_admin_spaces_pass_template_retrieve` | ok | H |
| PUT | `/admin/spaces/{id}/pass-template/` | `api_v1_admin_spaces_pass_template_update` | ok | H |
| GET | `/admin/spaces/{id}/photos/` | `api_v1_admin_spaces_photos_retrieve` | ok | H |
| POST | `/admin/spaces/{id}/photos/` | `api_v1_admin_spaces_photos_create` | ok | H |
| PUT | `/admin/spaces/{id}/photos/order/` | `api_v1_admin_spaces_photos_order_update` | ok | H |
| POST | `/admin/spaces/{id}/photos/presign/` | `api_v1_admin_spaces_photos_presign_create` | ok | H |
| PATCH | `/admin/spaces/{id}/photos/{photo_id}/` | `api_v1_admin_spaces_photos_partial_update` | ok | H |
| DELETE | `/admin/spaces/{id}/photos/{photo_id}/` | `api_v1_admin_spaces_photos_destroy` | ok | H |
| POST | `/admin/spaces/{id}/reactivate/` | `api_v1_admin_spaces_reactivate_create` | ok | H |
| POST | `/admin/spaces/{id}/recurring-bookings/` | `api_v1_admin_spaces_recurring_bookings_create` | ok | H |
| GET | `/admin/spaces/{id}/staff-grants/` | `api_v1_admin_spaces_staff_grants_retrieve` | ok | H |
| GET | `/admin/spaces/{id}/staff-invites/` | `api_v1_admin_spaces_staff_invites_retrieve` | ok | H |
| POST | `/admin/spaces/{id}/staff-invites/` | `api_v1_admin_spaces_staff_invites_create` | ok | H S |
| GET | `/admin/spaces/{id}/website/` | `api_v1_admin_spaces_website_retrieve` | ok | H |
| PUT | `/admin/spaces/{id}/website/` | `api_v1_admin_spaces_website_update` | ok | H |
| POST | `/admin/spaces/{id}/website/assets/` | `api_v1_admin_spaces_website_assets_create` | ok | H |
| GET | `/admin/spaces/{id}/website/assets/{asset_id}/` | `api_v1_admin_spaces_website_assets_retrieve` | ok | H |
| DELETE | `/admin/spaces/{id}/website/assets/{asset_id}/` | `api_v1_admin_spaces_website_assets_destroy` | ok | H |
| POST | `/admin/spaces/{id}/website/release/` | `api_v1_admin_spaces_website_release_create` | ok | H |
| GET | `/admin/staff-cards/{id}` | `api_v1_admin_staff_cards_retrieve` | ok | H |
| GET | `/admin/staff-cards/{id}/download` | `api_v1_admin_staff_cards_download_retrieve` | ok | H |
| GET | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_retrieve` | ok | H |
| POST | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_create` | ok | H |
| PATCH | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_partial_update` | ok | H |
| DELETE | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_destroy` | ok | H |
| GET | `/admin/staff-cards/{id}/print-face` | `api_v1_admin_staff_cards_print_face_retrieve` | ok | H |
| POST | `/admin/staff-cards/{id}/print-face` | `api_v1_admin_staff_cards_print_face_create` | ok | H |
| POST | `/admin/staff-cards/{id}/reissue` | `api_v1_admin_staff_cards_reissue_create` | ok | H |
| POST | `/admin/staff-cards/{id}/revoke` | `api_v1_admin_staff_cards_revoke_create` | ok | H |
| GET | `/admin/stock-transfers/{id}` | `api_v1_admin_stock_transfers_retrieve` | ok | H |
| GET | `/admin/stocktakes/{id}` | `api_v1_admin_stocktakes_retrieve` | ok | H |
| POST | `/admin/stocktakes/{id}/apply-adjustments` | `api_v1_admin_stocktakes_apply_adjustments_create` | ok | H |
| POST | `/admin/stocktakes/{id}/approve` | `api_v1_admin_stocktakes_approve_create` | ok | H |
| POST | `/admin/stocktakes/{id}/cancel` | `api_v1_admin_stocktakes_cancel_create` | ok | H |
| POST | `/admin/stocktakes/{id}/complete` | `api_v1_admin_stocktakes_complete_create` | ok | H |
| POST | `/admin/stocktakes/{id}/count-lines` | `api_v1_admin_stocktakes_count_lines_create` | ok | H |
| DELETE | `/admin/stocktakes/{id}/count-lines/{line_id}` | `api_v1_admin_stocktakes_count_lines_destroy` | ok | H |
| POST | `/admin/stocktakes/{id}/resolve-scan` | `api_v1_admin_stocktakes_resolve_scan_create` | ok | H |
| PATCH | `/admin/subject-maintenance/{id}` | `api_v1_admin_subject_maintenance_partial_update` | ok | H |
| POST | `/admin/subject-maintenance/{id}/run` | `api_v1_admin_subject_maintenance_run_create` | ok | H |
| GET | `/admin/technicians/{id}` | `api_v1_admin_technicians_retrieve` | ok | H |
| PATCH | `/admin/technicians/{id}` | `api_v1_admin_technicians_partial_update` | ok | H |
| DELETE | `/admin/technicians/{id}` | `api_v1_admin_technicians_destroy` | ok | H |
| POST | `/admin/technicians/{id}/consent` | `api_v1_admin_technicians_consent_create` | ok | H |
| POST | `/admin/technicians/{id}/opt-in-link` | `api_v1_admin_technicians_opt_in_link_create` | ok | H |
| GET | `/admin/users/booking-managers` | `api_v1_admin_users_booking_managers_list` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/booking-managers` | `api_v1_admin_users_booking_managers_create` | web-only | no makerspace to select: 403 |
| GET | `/admin/users/event-managers` | `api_v1_admin_users_event_managers_list` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/event-managers` | `api_v1_admin_users_event_managers_create` | web-only | no makerspace to select: 403 |
| GET | `/admin/users/handover` | `api_v1_admin_users_handover_list` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/handover` | `api_v1_admin_users_handover_create` | web-only | no makerspace to select: 403 |
| GET | `/admin/users/inventory-managers` | `api_v1_admin_users_inventory_managers_list` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/inventory-managers` | `api_v1_admin_users_inventory_managers_create` | web-only | no makerspace to select: 403 |
| GET | `/admin/users/machine-managers` | `api_v1_admin_users_machine_managers_list` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/machine-managers` | `api_v1_admin_users_machine_managers_create` | web-only | no makerspace to select: 403 |
| GET | `/admin/users/space-managers` | `api_v1_admin_users_space_managers_list` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/space-managers` | `api_v1_admin_users_space_managers_create` | web-only | no makerspace to select: 403 |
| POST | `/admin/users/{id}/reset-password` | `api_v1_admin_users_reset_password_create` | ok | H S? |
| DELETE | `/admin/warranty/documents/{id}` | `api_v1_admin_warranty_documents_destroy` | ok | H |
| GET | `/admin/warranty/documents/{id}/url` | `api_v1_admin_warranty_documents_url_retrieve` | ok | H |
| GET | `/admin/warranty/{id}/documents` | `api_v1_admin_warranty_documents_list` | ok | H |
| POST | `/admin/warranty/{id}/documents` | `api_v1_admin_warranty_documents_create` | ok | H |
| POST | `/admin/warranty/{id}/documents/presign` | `api_v1_admin_warranty_documents_presign_create` | ok | H |
| POST | `/admin/work-orders/{id}/assign` | `api_v1_admin_work_orders_assign_create` | ok | H |
| POST | `/admin/work-orders/{id}/status` | `api_v1_admin_work_orders_status_create` | ok | H |
| GET | `/guest-admin/makerspace/{makerspace_id}/active-loans` | `api_v1_guest_admin_makerspace_active_loans_list` | ok | H |
| POST | `/guest-admin/requests/{id}/return` | `api_v1_guest_admin_requests_return_create` | ok | H |
| GET | `/integrations/makerspace/{makerspace_id}/channels` | `api_v1_integrations_makerspace_channels_list` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/channels-test` | `api_v1_integrations_makerspace_channels_test_create` | ok | H |
| GET | `/integrations/makerspace/{makerspace_id}/channels/{channel}` | `api_v1_integrations_makerspace_channels_retrieve` | ok | H |
| PATCH | `/integrations/makerspace/{makerspace_id}/channels/{channel}` | `api_v1_integrations_makerspace_channels_partial_update` | ok | H S? |
| GET | `/integrations/makerspace/{makerspace_id}/delivery-logs` | `api_v1_integrations_makerspace_delivery_logs_retrieve` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/delivery-logs/{kind}/{id}/retry` | `api_v1_integrations_makerspace_delivery_logs_retry_create` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/delivery-test` | `api_v1_integrations_makerspace_delivery_test_create` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/discord/installation` | `api_v1_integrations_makerspace_discord_installation_create` | ok | H S |
| GET | `/integrations/makerspace/{makerspace_id}/email-suppressions` | `api_v1_integrations_makerspace_email_suppressions_retrieve` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/email-suppressions` | `api_v1_integrations_makerspace_email_suppressions_create` | ok | H |
| DELETE | `/integrations/makerspace/{makerspace_id}/email-suppressions/{id}` | `api_v1_integrations_makerspace_email_suppressions_destroy` | ok | H |
| POST | `/integrations/makerspace/{makerspace_id}/mattermost/installation` | `api_v1_integrations_makerspace_mattermost_installation_create` | ok | H S |
| POST | `/integrations/makerspace/{makerspace_id}/slack/install/start` | `api_v1_integrations_makerspace_slack_install_start_create` | ok | H |
| GET | `/integrations/makerspace/{makerspace_id}/timing-policy` | `api_v1_integrations_makerspace_timing_policy_retrieve` | ok | H |
| PATCH | `/integrations/makerspace/{makerspace_id}/timing-policy` | `api_v1_integrations_makerspace_timing_policy_partial_update` | ok | H S? |
| POST | `/integrations/makerspace/{makerspace_id}/whatsapp/twilio/templates/refresh` | `api_v1_integrations_makerspace_whatsapp_twilio_templates_refresh_create` | ok | H |
| POST | `/integrations/telegram/test-alert` | `api_v1_integrations_telegram_test_alert_create` | ok | H |
| GET | `/notifications/broadcasts/{makerspace_id}` | `api_v1_notifications_broadcasts_retrieve` | ok | H |
| POST | `/notifications/broadcasts/{makerspace_id}` | `api_v1_notifications_broadcasts_create` | ok | H |
| GET | `/notifications/broadcasts/{makerspace_id}/history` | `api_v1_notifications_broadcasts_history_retrieve` | ok | H |
| GET | `/notifications/broadcasts/{makerspace_id}/recipient-preview` | `api_v1_notifications_broadcasts_recipient_preview_retrieve` | ok | H |
| GET | `/notifications/makerspace/{makerspace_id}` | `api_v1_notifications_makerspace_list` | ok | H |
| POST | `/notifications/makerspace/{makerspace_id}/read-all` | `api_v1_notifications_makerspace_read_all_create` | ok | H |
| GET | `/notifications/makerspace/{makerspace_id}/unread-count` | `api_v1_notifications_makerspace_unread_count_retrieve` | ok | H |
| POST | `/notifications/makerspace/{makerspace_id}/{id}/read` | `api_v1_notifications_makerspace_read_create` | ok | H |
| GET | `/procurement/makerspace/{makerspace_id}/to-buy` | `api_v1_procurement_makerspace_to_buy_list` | ok | H |
| POST | `/procurement/makerspace/{makerspace_id}/to-buy` | `api_v1_procurement_makerspace_to_buy_create` | ok | H |
| GET | `/procurement/makerspace/{makerspace_id}/to-buy/counts` | `api_v1_procurement_makerspace_to_buy_counts_retrieve` | ok | H |
| GET | `/procurement/makerspace/{makerspace_id}/to-buy/export` | `api_v1_procurement_makerspace_to_buy_export_retrieve` | ok | H |
| GET | `/procurement/makerspace/{makerspace_id}/to-buy/machine-types` | `api_v1_procurement_makerspace_to_buy_machine_types_retrieve` | ok | H |
| GET | `/procurement/makerspace/{makerspace_id}/vendors` | `api_v1_procurement_makerspace_vendors_list` | ok | H |
| POST | `/procurement/makerspace/{makerspace_id}/vendors` | `api_v1_procurement_makerspace_vendors_create` | ok | H |
| PATCH | `/procurement/makerspace/{makerspace_id}/vendors/{id}` | `api_v1_procurement_makerspace_vendors_partial_update` | ok | H |
| DELETE | `/procurement/to-buy/receipts/{id}` | `api_v1_procurement_to_buy_receipts_destroy` | ok | H |
| GET | `/procurement/to-buy/receipts/{id}/url` | `api_v1_procurement_to_buy_receipts_url_retrieve` | ok | H |
| GET | `/procurement/to-buy/{id}` | `api_v1_procurement_to_buy_retrieve` | ok | H |
| PATCH | `/procurement/to-buy/{id}` | `api_v1_procurement_to_buy_partial_update` | ok | H |
| DELETE | `/procurement/to-buy/{id}` | `api_v1_procurement_to_buy_destroy` | ok | H |
| POST | `/procurement/to-buy/{id}/mark-bought` | `api_v1_procurement_to_buy_mark_bought_create` | ok | H |
| POST | `/procurement/to-buy/{id}/move-to-inventory` | `api_v1_procurement_to_buy_move_to_inventory_create` | ok | H |
| POST | `/procurement/to-buy/{id}/move-to-printing` | `api_v1_procurement_to_buy_move_to_printing_create` | ok | H |
| GET | `/procurement/to-buy/{id}/receipts` | `api_v1_procurement_to_buy_receipts_list` | ok | H |
| POST | `/procurement/to-buy/{id}/receipts` | `api_v1_procurement_to_buy_receipts_create` | ok | H |
| POST | `/procurement/to-buy/{id}/receipts/presign` | `api_v1_procurement_to_buy_receipts_presign_create` | ok | H |
| POST | `/procurement/to-buy/{id}/refill-consumable` | `api_v1_procurement_to_buy_refill_consumable_create` | ok | H |

### Other (111)

| Method | Path | operationId | Status | Note |
|---|---|---|---|---|
| GET | `/booking-integration/bookings/` | `api_v1_booking_integration_bookings_list` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/booking-integration/bookings/{id}/` | `api_v1_booking_integration_bookings_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/booking-integration/resources/` | `api_v1_booking_integration_resources_list` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/booking-integration/resources/{id}/` | `api_v1_booking_integration_resources_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/booking-integration/resources/{id}/bookings/` | `api_v1_booking_integration_resources_bookings_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/access/authorize` | `api_v1_device_adapter_v1_access_authorize_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/adapter/v1/access/cache` | `api_v1_device_adapter_v1_access_cache_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/access/offline-decisions` | `api_v1_device_adapter_v1_access_offline_decisions_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/artifacts` | `api_v1_device_adapter_v1_artifacts_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/artifacts/{id}/complete` | `api_v1_device_adapter_v1_artifacts_complete_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/adapter/v1/bindings` | `api_v1_device_adapter_v1_bindings_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/commands/lease` | `api_v1_device_adapter_v1_commands_lease_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/commands/{id}/ack` | `api_v1_device_adapter_v1_commands_ack_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/adapter/v1/config` | `api_v1_device_adapter_v1_config_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/config/ack` | `api_v1_device_adapter_v1_config_ack_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/events` | `api_v1_device_adapter_v1_events_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/hello` | `api_v1_device_adapter_v1_hello_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/jobs/lease` | `api_v1_device_adapter_v1_jobs_lease_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/jobs/{id}/ack` | `api_v1_device_adapter_v1_jobs_ack_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/adapter/v1/jobs/{id}/file` | `api_v1_device_adapter_v1_jobs_file_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/jobs/{id}/progress` | `api_v1_device_adapter_v1_jobs_progress_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/jobs/{id}/report` | `api_v1_device_adapter_v1_jobs_report_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/kiosk/sessions` | `api_v1_device_adapter_v1_kiosk_sessions_create` | n/a | called by a device, a station, a provider or the server itself |
| DELETE | `/device/adapter/v1/kiosk/sessions/{sid}` | `api_v1_device_adapter_v1_kiosk_sessions_destroy` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/kiosk/sessions/{sid}/evidence` | `api_v1_device_adapter_v1_kiosk_sessions_evidence_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/kiosk/sessions/{sid}/issue` | `api_v1_device_adapter_v1_kiosk_sessions_issue_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/kiosk/sessions/{sid}/return` | `api_v1_device_adapter_v1_kiosk_sessions_return_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/kiosk/sessions/{sid}/scan` | `api_v1_device_adapter_v1_kiosk_sessions_scan_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/media/{watch_id}/recording` | `api_v1_device_adapter_v1_media_recording_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/adapter/v1/media/{watch_id}/signal` | `api_v1_device_adapter_v1_media_signal_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/media/{watch_id}/signal` | `api_v1_device_adapter_v1_media_signal_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/media/{watch_id}/snapshot` | `api_v1_device_adapter_v1_media_snapshot_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/sessions/start` | `api_v1_device_adapter_v1_sessions_start_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/sessions/{id}/stop` | `api_v1_device_adapter_v1_sessions_stop_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/status` | `api_v1_device_adapter_v1_status_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/adapter/v1/time` | `api_v1_device_adapter_v1_time_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/adapter/v1/usage` | `api_v1_device_adapter_v1_usage_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/commands/lease` | `api_v1_device_commands_lease_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/commands/{id}/ack` | `api_v1_device_commands_ack_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/enrollments/{id}/challenge` | `api_v1_device_enrollments_challenge_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/enrollments/{id}/complete` | `api_v1_device_enrollments_complete_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/heartbeat` | `api_v1_device_heartbeat_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/integrations/jobs/{id}/report` | `api_v1_device_integrations_jobs_report_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/integrations/queue` | `api_v1_device_integrations_queue_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/device/label-commands/{id}/content` | `api_v1_device_label_commands_content_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/label-commands/{id}/result` | `api_v1_device_label_commands_result_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/printer-jobs/{id}/result` | `api_v1_device_printer_jobs_result_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/device/printer-jobs/{id}/telemetry` | `api_v1_device_printer_jobs_telemetry_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/event-checkin-stations/{public_token}/badge-receipts/` | `api_v1_event_checkin_stations_badge_receipts_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/event-checkin-stations/{public_token}/badge/{registration_id}/` | `api_v1_event_checkin_stations_badge_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/event-checkin-stations/{public_token}/roster/` | `api_v1_event_checkin_stations_roster_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/event-checkin-stations/{public_token}/session/` | `api_v1_event_checkin_stations_session_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/event-checkin-stations/{public_token}/session/` | `api_v1_event_checkin_stations_session_create` | n/a | called by a device, a station, a provider or the server itself |
| DELETE | `/event-checkin-stations/{public_token}/session/` | `api_v1_event_checkin_stations_session_destroy` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/event-checkin-stations/{public_token}/sync/` | `api_v1_event_checkin_stations_sync_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/events/` | `api_v1_events_list` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/events/applications/` | `api_v1_events_applications_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/events/orders/` | `api_v1_events_orders_list` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/events/orders/{id}/` | `api_v1_events_orders_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/events/{id}/` | `api_v1_events_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/events/{id}/participants/` | `api_v1_events_participants_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/health/` | `api_v1_health_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/health/readiness/` | `api_v1_health_readiness_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/discord/inbound` | `api_v1_integrations_makerspace_discord_inbound_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/integrations/makerspace/{makerspace_id}/discord/oauth/callback` | `api_v1_integrations_makerspace_discord_oauth_callback_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/discord/oauth/callback` | `api_v1_integrations_makerspace_discord_oauth_callback_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/mattermost/inbound` | `api_v1_integrations_makerspace_mattermost_inbound_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/integrations/makerspace/{makerspace_id}/mattermost/oauth/callback` | `api_v1_integrations_makerspace_mattermost_oauth_callback_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/mattermost/oauth/callback` | `api_v1_integrations_makerspace_mattermost_oauth_callback_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/slack/inbound` | `api_v1_integrations_makerspace_slack_inbound_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/integrations/makerspace/{makerspace_id}/slack/oauth/callback` | `api_v1_integrations_makerspace_slack_oauth_callback_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/slack/oauth/callback` | `api_v1_integrations_makerspace_slack_oauth_callback_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/integrations/makerspace/{makerspace_id}/whatsapp/meta/{generation}/{phone_number_id}/webhook` | `api_v1_integrations_makerspace_whatsapp_meta_webhook_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/whatsapp/meta/{generation}/{phone_number_id}/webhook` | `api_v1_integrations_makerspace_whatsapp_meta_webhook_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/whatsapp/twilio/{generation}/inbound` | `api_v1_integrations_makerspace_whatsapp_twilio_inbound_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/makerspace/{makerspace_id}/whatsapp/twilio/{generation}/status/{delivery_id}` | `api_v1_integrations_makerspace_whatsapp_twilio_status_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/messaging/twilio/m/{makerspace_id}/inbound` | `api_v1_integrations_messaging_twilio_m_inbound_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/messaging/twilio/m/{makerspace_id}/status` | `api_v1_integrations_messaging_twilio_m_status_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/messaging/twilio/platform/inbound` | `api_v1_integrations_messaging_twilio_platform_inbound_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/messaging/twilio/platform/status` | `api_v1_integrations_messaging_twilio_platform_status_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/integrations/messaging/whatsapp/m/{makerspace_id}` | `api_v1_integrations_messaging_whatsapp_m_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/messaging/whatsapp/m/{makerspace_id}` | `api_v1_integrations_messaging_whatsapp_m_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/integrations/messaging/whatsapp/platform` | `api_v1_integrations_messaging_whatsapp_platform_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/messaging/whatsapp/platform` | `api_v1_integrations_messaging_whatsapp_platform_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/integrations/telegram/webhook` | `api_v1_integrations_telegram_webhook_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/internal/cron/return-reminders` | `api_v1_internal_cron_return_reminders_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/internal/tls-check` | `api_v1_internal_tls_check_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/commands/online/` | `api_v1_kiosk_stations_commands_online_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/evidence/prepare/` | `api_v1_kiosk_stations_evidence_prepare_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/operator-lease/` | `api_v1_kiosk_stations_operator_lease_create` | n/a | called by a device, a station, a provider or the server itself |
| DELETE | `/kiosk-stations/{public_token}/operator-lease/` | `api_v1_kiosk_stations_operator_lease_destroy` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/replay/prepare/` | `api_v1_kiosk_stations_replay_prepare_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/replay/{client_command_id}/execute/` | `api_v1_kiosk_stations_replay_execute_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/session/` | `api_v1_kiosk_stations_session_create` | n/a | called by a device, a station, a provider or the server itself |
| DELETE | `/kiosk-stations/{public_token}/session/` | `api_v1_kiosk_stations_session_destroy` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/kiosk-stations/{public_token}/work-package/` | `api_v1_kiosk_stations_work_package_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/managed-hosting/webhooks/razorpay` | `api_v1_managed_hosting_webhooks_razorpay_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/managed-hosting/webhooks/stripe` | `api_v1_managed_hosting_webhooks_stripe_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/metrics/` | `api_v1_metrics_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/payments/connect/callback` | `api_v1_payments_connect_callback_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/space-displays/register/` | `api_v1_space_displays_register_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/space-displays/state/` | `api_v1_space_displays_state_by_header_token_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/space-displays/{token}/state/` | `api_v1_space_displays_state_by_path_token_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/wallet/apple/v1/devices/{device}/registrations/{pass_type}` | `api_v1_wallet_apple_v1_devices_registrations_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/wallet/apple/v1/devices/{device}/registrations/{pass_type}/{serial}` | `api_v1_wallet_apple_v1_devices_registrations_create` | n/a | called by a device, a station, a provider or the server itself |
| DELETE | `/wallet/apple/v1/devices/{device}/registrations/{pass_type}/{serial}` | `api_v1_wallet_apple_v1_devices_registrations_destroy` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/wallet/apple/v1/log` | `api_v1_wallet_apple_v1_log_create` | n/a | called by a device, a station, a provider or the server itself |
| GET | `/wallet/apple/v1/passes/{pass_type}/{serial}` | `api_v1_wallet_apple_v1_passes_retrieve` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/webhooks/razorpay/{public_code}` | `api_v1_webhooks_razorpay_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/webhooks/stripe/connect` | `api_v1_webhooks_stripe_connect_create` | n/a | called by a device, a station, a provider or the server itself |
| POST | `/webhooks/stripe/{public_code}` | `api_v1_webhooks_stripe_create` | n/a | called by a device, a station, a provider or the server itself |

## Every new or changed operation since 0.11.0 (763)

A dated record, made on 2026-11-12; operations added later are in the tables above only. Who may call an operation today
is said there, not here.

Change: n = new, c = changed (request/response/auth), r = operationId renamed. Audience is derived from the path.

| Chg | Method | Path | operationId | Audience |
|---|---|---|---|---|
| n | GET | `/admin/adapter-artifacts/{id}/url` | `api_v1_admin_adapter_artifacts_url_retrieve` | staff |
| n | GET | `/admin/adapter-bindings/{id}` | `api_v1_admin_adapter_bindings_retrieve` | staff |
| n | DELETE | `/admin/adapter-bindings/{id}` | `api_v1_admin_adapter_bindings_destroy` | staff |
| n | POST | `/admin/adapter-bindings/{id}/aim` | `api_v1_admin_adapter_bindings_aim_create` | staff |
| n | GET | `/admin/adapter-bindings/{id}/artifacts` | `api_v1_admin_adapter_bindings_artifacts_retrieve` | staff |
| n | POST | `/admin/adapter-bindings/{id}/commands` | `api_v1_admin_adapter_bindings_commands_create` | staff |
| n | PUT | `/admin/adapter-bindings/{id}/config` | `api_v1_admin_adapter_bindings_config_update` | staff |
| n | GET | `/admin/adapter-bindings/{id}/detections` | `api_v1_admin_adapter_bindings_detections_retrieve` | staff |
| n | POST | `/admin/adapter-bindings/{id}/indicate` | `api_v1_admin_adapter_bindings_indicate_create` | staff |
| n | GET | `/admin/adapter-bindings/{id}/jobs` | `api_v1_admin_adapter_bindings_jobs_retrieve` | staff |
| n | POST | `/admin/adapter-bindings/{id}/jobs` | `api_v1_admin_adapter_bindings_jobs_create` | staff |
| n | POST | `/admin/adapter-bindings/{id}/jog` | `api_v1_admin_adapter_bindings_jog_create` | staff |
| n | POST | `/admin/adapter-bindings/{id}/log-bundle` | `api_v1_admin_adapter_bindings_log_bundle_create` | staff |
| n | GET | `/admin/adapter-bindings/{id}/poses` | `api_v1_admin_adapter_bindings_poses_list` | staff |
| n | PUT | `/admin/adapter-bindings/{id}/poses` | `api_v1_admin_adapter_bindings_poses_update` | staff |
| n | DELETE | `/admin/adapter-bindings/{id}/poses` | `api_v1_admin_adapter_bindings_poses_destroy` | staff |
| n | GET | `/admin/adapter-bindings/{id}/position` | `api_v1_admin_adapter_bindings_position_retrieve` | staff |
| n | GET | `/admin/adapter-bindings/{id}/telemetry` | `api_v1_admin_adapter_bindings_telemetry_retrieve` | staff |
| n | POST | `/admin/adapter-bindings/{id}/watch` | `api_v1_admin_adapter_bindings_watch_create` | staff |
| n | DELETE | `/admin/adapter-credentials/{id}` | `api_v1_admin_adapter_credentials_destroy` | staff |
| n | DELETE | `/admin/adapter-watches/{id}` | `api_v1_admin_adapter_watches_destroy` | staff |
| n | POST | `/admin/adapter-watches/{id}/snapshot` | `api_v1_admin_adapter_watches_snapshot_create` | staff |
| n | GET | `/admin/adapters/{id}` | `api_v1_admin_adapters_retrieve` | staff |
| n | GET | `/admin/adapters/{id}/access-decisions` | `api_v1_admin_adapters_access_decisions_retrieve` | staff |
| n | POST | `/admin/adapters/{id}/bindings` | `api_v1_admin_adapters_bindings_create` | staff |
| n | GET | `/admin/adapters/{id}/commands` | `api_v1_admin_adapters_commands_list` | staff |
| n | GET | `/admin/adapters/{id}/config-versions` | `api_v1_admin_adapters_config_versions_list` | staff |
| n | POST | `/admin/adapters/{id}/config-versions` | `api_v1_admin_adapters_config_versions_create` | staff |
| n | GET | `/admin/adapters/{id}/events` | `api_v1_admin_adapters_events_list` | staff |
| n | GET | `/admin/adapters/{id}/usage` | `api_v1_admin_adapters_usage_retrieve` | staff |
| n | GET | `/admin/adapters/{id}/webhook` | `api_v1_admin_adapters_webhook_retrieve` | staff |
| n | PUT | `/admin/adapters/{id}/webhook` | `api_v1_admin_adapters_webhook_update` | staff |
| n | DELETE | `/admin/adapters/{id}/webhook` | `api_v1_admin_adapters_webhook_destroy` | staff |
| n | GET | `/admin/adapters/{id}/webhook/deliveries` | `api_v1_admin_adapters_webhook_deliveries_retrieve` | staff |
| n | POST | `/admin/adapters/{id}/webhook/rotate` | `api_v1_admin_adapters_webhook_rotate_create` | staff |
| c | GET | `/admin/analytics/{report_key}` | `api_v1_admin_analytics_retrieve` | staff |
| c | PATCH | `/admin/assets/{id}` | `api_v1_admin_assets_partial_update` | staff |
| c | POST | `/admin/assets/{id}/fix-status` | `api_v1_admin_assets_fix_status_create` | staff |
| c | POST | `/admin/assets/{id}/qr` | `api_v1_admin_assets_qr_create` | staff |
| c | GET | `/admin/assets/{id}/qr-history` | `api_v1_admin_assets_qr_history_retrieve` | staff |
| c | GET | `/admin/audit-logs` | `api_v1_admin_audit_logs_list` | staff |
| n | GET | `/admin/bookings/{id}/readiness/` | `api_v1_admin_bookings_readiness_retrieve` | staff |
| n | POST | `/admin/bulk/bookings/{decision}` | `api_v1_admin_bulk_bookings_create` | staff |
| n | POST | `/admin/bulk/event-registrations/{decision}` | `api_v1_admin_bulk_event_registrations_create` | staff |
| n | POST | `/admin/bulk/requests/{decision}` | `api_v1_admin_bulk_requests_create` | staff |
| c | DELETE | `/admin/card-designs/{id}` | `api_v1_admin_card_designs_destroy` | staff |
| n | POST | `/admin/card-designs/{id}/apply-template` | `api_v1_admin_card_designs_apply_template_create` | staff |
| n | POST | `/admin/card-designs/{id}/archive` | `api_v1_admin_card_designs_archive_create` | staff |
| n | GET | `/admin/card-designs/{id}/asset-library` | `api_v1_admin_card_designs_asset_library_list` | staff |
| n | DELETE | `/admin/card-designs/{id}/asset-library/{asset_id}` | `api_v1_admin_card_designs_asset_library_destroy` | staff |
| n | GET | `/admin/card-designs/{id}/badge-export` | `api_v1_admin_card_designs_badge_export_retrieve` | staff |
| n | POST | `/admin/card-designs/{id}/badge-import` | `api_v1_admin_card_designs_badge_import_create` | staff |
| n | POST | `/admin/card-designs/{id}/barcode` | `api_v1_admin_card_designs_barcode_create` | staff |
| n | GET | `/admin/card-designs/{id}/brand-kit` | `api_v1_admin_card_designs_brand_kit_retrieve` | staff |
| n | POST | `/admin/card-designs/{id}/convert-to-free-canvas` | `api_v1_admin_card_designs_convert_to_free_canvas_create` | staff |
| n | POST | `/admin/card-designs/{id}/csv-merge` | `api_v1_admin_card_designs_csv_merge_create` | staff |
| c | POST | `/admin/card-designs/{id}/reset` | `api_v1_admin_card_designs_reset_create` | staff |
| c | GET | `/admin/card-designs/{id}/templates` | `api_v1_admin_card_designs_templates_list` | staff |
| n | POST | `/admin/card-designs/{id}/unarchive` | `api_v1_admin_card_designs_unarchive_create` | staff |
| n | GET | `/admin/card-templates/{id}` | `api_v1_admin_card_templates_retrieve` | staff |
| n | PATCH | `/admin/card-templates/{id}` | `api_v1_admin_card_templates_partial_update` | staff |
| n | DELETE | `/admin/card-templates/{id}` | `api_v1_admin_card_templates_destroy` | staff |
| n | POST | `/admin/card-templates/{id}/duplicate` | `api_v1_admin_card_templates_duplicate_create` | staff |
| n | GET | `/admin/card-templates/{id}/export` | `api_v1_admin_card_templates_export_retrieve` | staff |
| n | GET | `/admin/card-verifications/{token}/staff` | `api_v1_admin_card_verifications_staff_retrieve` | staff |
| c | GET | `/admin/categories/{id}` | `api_v1_admin_categories_retrieve` | staff |
| c | PATCH | `/admin/categories/{id}` | `api_v1_admin_categories_partial_update` | staff |
| c | DELETE | `/admin/categories/{id}` | `api_v1_admin_categories_destroy` | staff |
| c | POST | `/admin/certification-grants/{id}/renew` | `api_v1_admin_certification_grants_renew_create` | staff |
| c | POST | `/admin/certification-grants/{id}/revoke` | `api_v1_admin_certification_grants_revoke_create` | staff |
| c | PATCH | `/admin/certification-types/{id}` | `api_v1_admin_certification_types_partial_update` | staff |
| c | DELETE | `/admin/certification-types/{id}` | `api_v1_admin_certification_types_destroy` | staff |
| c | GET | `/admin/certification-types/{id}/grants` | `api_v1_admin_certification_types_grants_retrieve` | staff |
| c | POST | `/admin/certification-types/{id}/grants` | `api_v1_admin_certification_types_grants_create` | staff |
| c | GET | `/admin/certification-types/{id}/members` | `api_v1_admin_certification_types_members_retrieve` | staff |
| c | GET | `/admin/containers/{id}/contents` | `api_v1_admin_containers_contents_retrieve` | staff |
| c | GET | `/admin/containers/{id}/history` | `api_v1_admin_containers_history_retrieve` | staff |
| c | PATCH | `/admin/event-id-cards/{id}` | `api_v1_admin_event_id_cards_partial_update` | staff |
| n | GET | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_retrieve` | staff |
| n | POST | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_create` | staff |
| n | PATCH | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_partial_update` | staff |
| n | DELETE | `/admin/event-id-cards/{id}/photo-cutout` | `api_v1_admin_event_id_cards_photo_cutout_destroy` | staff |
| n | POST | `/admin/event-series-invites/{id}/revoke/` | `api_v1_admin_event_series_invites_revoke_create` | staff |
| n | GET | `/admin/event-series/{id}/invites/` | `api_v1_admin_event_series_invites_retrieve` | staff |
| n | POST | `/admin/event-series/{id}/invites/` | `api_v1_admin_event_series_invites_create` | staff |
| c | GET | `/admin/event-series/{id}/staff-grants/` | `api_v1_admin_event_series_staff_grants_retrieve` | staff |
| c | GET | `/admin/event-series/{id}/staff-invites/` | `api_v1_admin_event_series_staff_invites_retrieve` | staff |
| c | POST | `/admin/event-series/{id}/staff-invites/` | `api_v1_admin_event_series_staff_invites_create` | staff |
| c | PATCH | `/admin/event-staff-grants/{id}/` | `api_v1_admin_event_staff_grants_partial_update` | staff |
| c | POST | `/admin/event-staff-grants/{id}/revoke/` | `api_v1_admin_event_staff_grants_revoke_create` | staff |
| c | POST | `/admin/event-staff-invites/{id}/revoke/` | `api_v1_admin_event_staff_invites_revoke_create` | staff |
| c | PATCH | `/admin/events/{id}/` | `api_v1_admin_events_partial_update` | staff |
| n | DELETE | `/admin/events/{id}/` | `api_v1_admin_events_destroy` | staff |
| c | GET | `/admin/events/{id}/analytics/extras/` | `api_v1_admin_events_analytics_extras_retrieve` | staff |
| n | GET | `/admin/events/{id}/badge-designs` | `api_v1_admin_events_badge_designs_retrieve` | staff |
| n | POST | `/admin/events/{id}/badge-designs/{role}` | `api_v1_admin_events_badge_designs_create` | staff |
| n | GET | `/admin/events/{id}/badges/desk` | `api_v1_admin_events_badges_desk_retrieve` | staff |
| n | POST | `/admin/events/{id}/badges/print-receipts` | `api_v1_admin_events_badges_print_receipts_create` | staff |
| c | POST | `/admin/events/{id}/broadcasts/` | `api_v1_admin_events_broadcasts_create` | staff |
| n | DELETE | `/admin/events/{id}/broadcasts/{campaign_id}/` | `api_v1_admin_events_broadcasts_destroy` | staff |
| c | POST | `/admin/events/{id}/cancel/` | `api_v1_admin_events_cancel_create` | staff |
| c | GET | `/admin/events/{id}/card-designs` | `api_v1_admin_events_card_designs_retrieve` | staff |
| n | GET | `/admin/events/{id}/certificate-artwork/by-resource/{resource_id}/` | `api_v1_admin_events_certificate_artwork_by_resource_retrieve` | staff |
| n | POST | `/admin/events/{id}/checkin-lists/{list_id}/scan/{scan_id}/undo/` | `api_v1_admin_events_checkin_lists_scan_undo_create` | staff |
| n | POST | `/admin/events/{id}/checkin-lists/reorder/` | `api_v1_admin_events_checkin_lists_reorder_create` | staff |
| c | GET | `/admin/events/{id}/crew/` | `api_v1_admin_events_crew_list` | staff |
| n | PATCH | `/admin/events/{id}/crew/{crew_id}/` | `api_v1_admin_events_crew_partial_update` | staff |
| n | POST | `/admin/events/{id}/crew/reorder/` | `api_v1_admin_events_crew_reorder_create` | staff |
| n | GET | `/admin/events/{id}/guest-passes/` | `api_v1_admin_events_guest_passes_retrieve` | staff |
| n | GET | `/admin/events/{id}/hackathon/mlh-presets/` | `api_v1_admin_events_hackathon_mlh_presets_list` | staff |
| r | GET | `/admin/events/{id}/judge-assignments/` | `api_v1_admin_events_judge_assignments_list` | staff |
| r | GET | `/admin/events/{id}/judge-assignments/{assignment_id}/` | `api_v1_admin_events_judge_assignments_retrieve` | staff |
| c | POST | `/admin/events/{id}/judging-rounds/{round_id}/assign/` | `api_v1_admin_events_judging_rounds_assign_create` | staff |
| n | GET | `/admin/events/{id}/judging/scores-export/` | `api_v1_admin_events_judging_scores_export_retrieve` | staff |
| c | GET | `/admin/events/{id}/lists/{list_key}/` | `api_v1_admin_events_lists_retrieve` | staff |
| c | GET | `/admin/events/{id}/lists/{list_key}/export/` | `api_v1_admin_events_lists_export_retrieve` | staff |
| n | GET | `/admin/events/{id}/lists/{list_key}/presets/` | `api_v1_admin_events_lists_presets_retrieve` | staff |
| n | GET | `/admin/events/{id}/loans/` | `api_v1_admin_events_loans_retrieve` | staff |
| c | GET | `/admin/events/{id}/prize-claims/` | `api_v1_admin_events_prize_claims_retrieve` | staff |
| c | POST | `/admin/events/{id}/prize-shares/{share_id}/reveal/` | `api_v1_admin_events_prize_shares_reveal_create` | staff |
| c | GET | `/admin/events/{id}/registrations/` | `api_v1_admin_events_registrations_retrieve` | staff |
| n | POST | `/admin/events/{id}/reimbursements/staff-claims/` | `api_v1_admin_events_reimbursements_staff_claims_create` | staff |
| n | POST | `/admin/events/{id}/results/unpublish/` | `api_v1_admin_events_results_unpublish_create` | staff |
| c | GET | `/admin/events/{id}/staff-grants/` | `api_v1_admin_events_staff_grants_retrieve` | staff |
| c | GET | `/admin/events/{id}/staff-invites/` | `api_v1_admin_events_staff_invites_retrieve` | staff |
| c | POST | `/admin/events/{id}/staff-invites/` | `api_v1_admin_events_staff_invites_create` | staff |
| n | POST | `/admin/events/{id}/submissions/{submission_id}/reinstate/` | `api_v1_admin_events_submissions_reinstate_create` | staff |
| c | GET | `/admin/events/{id}/teams/{team_id}/` | `api_v1_admin_events_teams_retrieve` | staff |
| n | POST | `/admin/events/{id}/teams/{team_id}/delete/` | `api_v1_admin_events_teams_delete_create` | staff |
| n | POST | `/admin/events/{id}/teams/{team_id}/move-member/` | `api_v1_admin_events_teams_move_member_create` | staff |
| n | POST | `/admin/events/{id}/teams/{team_id}/rename/` | `api_v1_admin_events_teams_rename_create` | staff |
| n | POST | `/admin/events/{id}/teams/{team_id}/restore/` | `api_v1_admin_events_teams_restore_create` | staff |
| n | GET | `/admin/events/insights/` | `api_v1_admin_events_insights_retrieve` | staff |
| c | GET | `/admin/evidence/{id}` | `api_v1_admin_evidence_retrieve` | staff |
| n | POST | `/admin/guest-certification-grants/{id}/revoke` | `api_v1_admin_guest_certification_grants_revoke_create` | staff |
| c | DELETE | `/admin/id-programme-cards/{id}` | `api_v1_admin_id_programme_cards_destroy` | staff |
| c | DELETE | `/admin/id-programmes/{id}` | `api_v1_admin_id_programmes_destroy` | staff |
| n | POST | `/admin/id-programmes/{id}/archive` | `api_v1_admin_id_programmes_archive_create` | staff |
| n | POST | `/admin/id-programmes/{id}/unarchive` | `api_v1_admin_id_programmes_unarchive_create` | staff |
| n | PATCH | `/admin/incident-actions/{id}` | `api_v1_admin_incident_actions_partial_update` | staff |
| n | GET | `/admin/incidents/{id}` | `api_v1_admin_incidents_retrieve` | staff |
| n | PATCH | `/admin/incidents/{id}` | `api_v1_admin_incidents_partial_update` | staff |
| n | POST | `/admin/incidents/{id}/actions` | `api_v1_admin_incidents_actions_create` | staff |
| n | GET | `/admin/incidents/{id}/assignees` | `api_v1_admin_incidents_assignees_retrieve` | staff |
| n | DELETE | `/admin/induction-links/{id}` | `api_v1_admin_induction_links_destroy` | staff |
| c | POST | `/admin/inventory/{id}/adjust-quantity` | `api_v1_admin_inventory_adjust_quantity_create` | staff |
| c | DELETE | `/admin/inventory/{id}/image` | `api_v1_admin_inventory_image_destroy` | staff |
| c | GET | `/admin/inventory/{id}/lending-history` | `api_v1_admin_inventory_lending_history_retrieve` | staff |
| c | POST | `/admin/inventory/{id}/needs-fix` | `api_v1_admin_inventory_needs_fix_create` | staff |
| c | GET | `/admin/inventory/{id}/qr-history` | `api_v1_admin_inventory_qr_history_retrieve` | staff |
| c | GET | `/admin/inventory/{product_pk}/assets` | `api_v1_admin_inventory_assets_list` | staff |
| c | GET | `/admin/inventory/needs-fix` | `api_v1_admin_inventory_needs_fix_list` | staff |
| c | GET | `/admin/ledger` | `api_v1_admin_ledger_retrieve` | staff |
| c | GET | `/admin/ledger/export` | `api_v1_admin_ledger_export_retrieve` | staff |
| n | POST | `/admin/machine-access/{id}/revoke` | `api_v1_admin_machine_access_revoke_create` | staff |
| c | GET | `/admin/machine-service/consumable-pools/{id}` | `api_v1_admin_machine_service_consumable_pools_retrieve` | staff |
| c | PATCH | `/admin/machine-service/consumable-pools/{id}` | `api_v1_admin_machine_service_consumable_pools_partial_update` | staff |
| c | POST | `/admin/machine-service/consumable-pools/{id}/adjustments` | `api_v1_admin_machine_service_consumable_pools_adjustments_create` | staff |
| c | GET | `/admin/machines/{id}` | `api_v1_admin_machines_retrieve` | staff |
| c | GET | `/admin/machines/{id}/documents` | `api_v1_admin_machines_documents_list` | staff |
| c | GET | `/admin/machines/{id}/error-logs` | `api_v1_admin_machines_error_logs_list` | staff |
| n | PATCH | `/admin/machines/{id}/open-access` | `api_v1_admin_machines_open_access_partial_update` | staff |
| c | GET | `/admin/machines/{id}/operators` | `api_v1_admin_machines_operators_list` | staff |
| c | DELETE | `/admin/machines/{id}/operators/{user_pk}` | `api_v1_admin_machines_operators_destroy` | staff |
| c | GET | `/admin/machines/{id}/publicity` | `api_v1_admin_machines_publicity_retrieve` | staff |
| c | POST | `/admin/machines/{id}/retire` | `api_v1_admin_machines_retire_create` | staff |
| c | POST | `/admin/machines/{id}/unretire` | `api_v1_admin_machines_unretire_create` | staff |
| c | GET | `/admin/machines/{id}/usage` | `api_v1_admin_machines_usage_list` | staff |
| c | DELETE | `/admin/machines/documents/{id}` | `api_v1_admin_machines_documents_destroy` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/adapter-credentials` | `api_v1_admin_makerspace_adapter_credentials_list` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/adapter-credentials` | `api_v1_admin_makerspace_adapter_credentials_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/adapters` | `api_v1_admin_makerspace_adapters_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/allowances` | `api_v1_admin_makerspace_allowances_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/{report_key}` | `api_v1_admin_makerspace_analytics_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/active-loans` | `api_v1_admin_makerspace_analytics_active_loans_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/booking-utilization` | `api_v1_admin_makerspace_analytics_booking_utilization_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/damaged-lost` | `api_v1_admin_makerspace_analytics_damaged_lost_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/damaged-missing` | `api_v1_admin_makerspace_analytics_damaged_missing_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/event-attendance` | `api_v1_admin_makerspace_analytics_event_attendance_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/fablab-health` | `api_v1_admin_makerspace_analytics_fablab_health_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/machine-usage` | `api_v1_admin_makerspace_analytics_machine_usage_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/maintenance-activity` | `api_v1_admin_makerspace_analytics_maintenance_activity_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/member-activity` | `api_v1_admin_makerspace_analytics_member_activity_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/most-lent` | `api_v1_admin_makerspace_analytics_most_lent_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/payment-reconciliation` | `api_v1_admin_makerspace_analytics_payment_reconciliation_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/qr-scans` | `api_v1_admin_makerspace_analytics_qr_scans_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/recently-added` | `api_v1_admin_makerspace_analytics_recently_added_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/returns` | `api_v1_admin_makerspace_analytics_returns_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/summary` | `api_v1_admin_makerspace_analytics_summary_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/taken-items` | `api_v1_admin_makerspace_analytics_taken_items_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/analytics/top-borrowers` | `api_v1_admin_makerspace_analytics_top_borrowers_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/anthias-players` | `api_v1_admin_makerspace_anthias_players_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/anthias-players` | `api_v1_admin_makerspace_anthias_players_create` | staff |
| n | PATCH | `/admin/makerspace/{makerspace_id}/anthias-players/{id}` | `api_v1_admin_makerspace_anthias_players_partial_update` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/anthias-players/{id}` | `api_v1_admin_makerspace_anthias_players_destroy` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/anthias-players/{id}/sync` | `api_v1_admin_makerspace_anthias_players_sync_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/anthias-players/{id}/test` | `api_v1_admin_makerspace_anthias_players_test_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/area-overview/{section}` | `api_v1_admin_makerspace_area_overview_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/billing/cash-handovers` | `api_v1_admin_makerspace_billing_cash_handovers_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/billing/collection-sheet` | `api_v1_admin_makerspace_billing_collection_sheet_create` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/categories` | `api_v1_admin_makerspace_categories_list` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/categories` | `api_v1_admin_makerspace_categories_create` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/certification-types` | `api_v1_admin_makerspace_certification_types_retrieve` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/certification-types` | `api_v1_admin_makerspace_certification_types_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/consumables/{id}/equipment-sources` | `api_v1_admin_makerspace_consumables_equipment_sources_retrieve` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/consumables/{id}/use` | `api_v1_admin_makerspace_consumables_use_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/consumables/planned-shortages` | `api_v1_admin_makerspace_consumables_planned_shortages_list` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/dashboard/attention` | `api_v1_admin_makerspace_dashboard_attention_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/direct-loan-members` | `api_v1_admin_makerspace_direct_loan_members_list` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/direct-loans` | `api_v1_admin_makerspace_direct_loans_list` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/booking-context` | `api_v1_admin_makerspace_direct_loans_booking_context_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/booking-context` | `api_v1_admin_makerspace_direct_loans_booking_context_update` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/booking-context` | `api_v1_admin_makerspace_direct_loans_booking_context_destroy` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/event-context` | `api_v1_admin_makerspace_direct_loans_event_context_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/event-context` | `api_v1_admin_makerspace_direct_loans_event_context_update` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/direct-loans/{loan_id}/event-context` | `api_v1_admin_makerspace_direct_loans_event_context_destroy` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/donations/{id}/claim/confirm` | `api_v1_admin_makerspace_donations_claim_confirm_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/donations/{id}/claim/reject` | `api_v1_admin_makerspace_donations_claim_reject_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/donations/{id}/receipt/reissue` | `api_v1_admin_makerspace_donations_receipt_reissue_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/donations/donors` | `api_v1_admin_makerspace_donations_donors_list` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/donations/export.csv` | `api_v1_admin_makerspace_donations_export.csv_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/donations/settings` | `api_v1_admin_makerspace_donations_settings_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/email/test` | `api_v1_admin_makerspace_email_test_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/equipment-kits` | `api_v1_admin_makerspace_equipment_kits_list` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/equipment-kits` | `api_v1_admin_makerspace_equipment_kits_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}` | `api_v1_admin_makerspace_equipment_kit_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}/archive` | `api_v1_admin_makerspace_equipment_kits_archive_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}/publication` | `api_v1_admin_makerspace_equipment_kits_publication_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/equipment-kits/{kit_id}/versions` | `api_v1_admin_makerspace_equipment_kits_versions_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/equipment-requests/contextual` | `api_v1_admin_makerspace_equipment_requests_contextual_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/event-registration-queue` | `api_v1_admin_makerspace_event_registration_queue_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/event-room-choices` | `api_v1_admin_makerspace_event_room_choices_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/booking-link` | `api_v1_admin_makerspace_events_booking_link_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/booking-link` | `api_v1_admin_makerspace_events_booking_link_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/booking-link/replacement` | `api_v1_admin_makerspace_events_booking_link_replacement_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-availability` | `api_v1_admin_makerspace_events_equipment_availability_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-desk` | `api_v1_admin_makerspace_events_equipment_desk_retrieve` | staff |
| n | PATCH | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-desk` | `api_v1_admin_makerspace_events_equipment_desk_partial_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-kits` | `api_v1_admin_makerspace_events_equipment_kits_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-plan` | `api_v1_admin_makerspace_events_equipment_plan_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/equipment-request-products` | `api_v1_admin_makerspace_events_equipment_request_products_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/machine-use` | `api_v1_admin_makerspace_events_machine_use_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/machine-use/{link_id}/cost` | `api_v1_admin_makerspace_events_machine_use_cost_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/venue` | `api_v1_admin_makerspace_events_venue_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines` | `api_v1_admin_makerspace_events_workshop_machines_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines` | `api_v1_admin_makerspace_events_workshop_machines_create` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines/{link_id}` | `api_v1_admin_makerspace_events_workshop_machines_destroy` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/{event_id}/workshop-machines/{link_id}/replacement` | `api_v1_admin_makerspace_events_workshop_machines_replacement_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/events/with-room` | `api_v1_admin_makerspace_events_with_room_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/finance/events/{event_id}/linked` | `finance_event_linked_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/inventory` | `api_v1_admin_makerspace_inventory_list` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/inventory/import/jobs` | `api_v1_admin_makerspace_inventory_import_jobs_create` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/inventory/import/jobs/{job_id}` | `api_v1_admin_makerspace_inventory_import_jobs_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/ledger` | `api_v1_admin_makerspace_ledger_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/ledger/export` | `api_v1_admin_makerspace_ledger_export_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/legal-pages/{slug}` | `api_v1_admin_makerspace_legal_pages_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/legal-pages/{slug}` | `api_v1_admin_makerspace_legal_pages_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/limits` | `api_v1_admin_makerspace_limits_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/machine-types` | `api_v1_admin_makerspace_machine_types_list` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/machine-types/{machine_type_id}/adapter-profile` | `api_v1_admin_makerspace_machine_types_adapter_profile_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/machine-types/{machine_type_id}/adapter-profile` | `api_v1_admin_makerspace_machine_types_adapter_profile_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/machine-use/{kind}/{id}/event` | `api_v1_admin_makerspace_machine_use_event_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/machine-use/{kind}/{id}/event` | `api_v1_admin_makerspace_machine_use_event_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/machine-use/events` | `api_v1_admin_makerspace_machine_use_events_list` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/machines` | `api_v1_admin_makerspace_machines_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/members/{user_id}/included-hours` | `api_v1_admin_makerspace_members_included_hours_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/notification-destinations/{destination_id}/rotate-secret` | `api_v1_admin_makerspace_notification_destinations_rotate_secret_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/` | `api_v1_admin_makerspace_organizations_hours_bank_retrieve` | staff |
| n | PATCH | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/` | `api_v1_admin_makerspace_organizations_hours_bank_partial_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/ledger/` | `api_v1_admin_makerspace_organizations_hours_bank_ledger_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/organizations/{organization_id}/hours-bank/ledger/` | `api_v1_admin_makerspace_organizations_hours_bank_ledger_create` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/payments` | `api_v1_admin_makerspace_payments_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/area-pay-link` | `api_v1_admin_makerspace_payments_area_pay_link_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/payments/{payment_id}/area-reminder` | `api_v1_admin_makerspace_payments_area_reminder_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/payments/area-queue` | `api_v1_admin_makerspace_payments_area_queue_list` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/payments/area-queue/claims` | `api_v1_admin_makerspace_payments_area_queue_claims_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/payments/area-queue/claims/{claim_id}/confirm` | `api_v1_admin_makerspace_payments_area_queue_claims_confirm_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/payments/area-queue/claims/{claim_id}/reject` | `api_v1_admin_makerspace_payments_area_queue_claims_reject_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/payments/area-queue/summary` | `api_v1_admin_makerspace_payments_area_queue_summary_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/presence-displays` | `api_v1_admin_makerspace_presence_displays_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/presence-displays` | `api_v1_admin_makerspace_presence_displays_create` | staff |
| n | PATCH | `/admin/makerspace/{makerspace_id}/presence-displays/{id}` | `api_v1_admin_makerspace_presence_displays_partial_update` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/presence-displays/{id}` | `api_v1_admin_makerspace_presence_displays_destroy` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/presence-displays/{id}/link` | `api_v1_admin_makerspace_presence_displays_link_rotate_create` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/presence-displays/{id}/players` | `api_v1_admin_makerspace_presence_displays_players_update` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/presence-displays/link` | `api_v1_admin_makerspace_presence_displays_link_provision_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/presence-now-config` | `api_v1_admin_makerspace_presence_now_config_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/presence-now-config` | `api_v1_admin_makerspace_presence_now_config_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/presence-sessions/{account_id}/related` | `api_v1_admin_makerspace_presence_sessions_related_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/presence-sessions/check-in-guests` | `api_v1_admin_makerspace_presence_sessions_check_in_guests_retrieve` | staff |
| c | PUT | `/admin/makerspace/{makerspace_id}/pricing/{domain}` | `api_v1_admin_makerspace_pricing_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/problem-reports` | `api_v1_admin_makerspace_problem_reports_retrieve` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/problem-reports/{id}/triage` | `api_v1_admin_makerspace_problem_reports_triage_create` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/qr-print-batches` | `api_v1_admin_makerspace_qr_print_batches_list` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/qr-print-batches` | `api_v1_admin_makerspace_qr_print_batches_create` | staff |
| c | POST | `/admin/makerspace/{makerspace_id}/refund-cases/{case_id}/approve` | `api_v1_admin_makerspace_refund_cases_approve_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/related-facts/bookings/{booking_id}` | `api_v1_admin_makerspace_related_facts_bookings_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/related-facts/events/{event_id}` | `api_v1_admin_makerspace_related_facts_events_retrieve` | staff |
| c | GET | `/admin/makerspace/{makerspace_id}/reports/{report_key}/export` | `api_v1_admin_makerspace_reports_export_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/requests/{request_id}/booking-context` | `api_v1_admin_makerspace_requests_booking_context_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/requests/{request_id}/booking-context` | `api_v1_admin_makerspace_requests_booking_context_update` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/requests/{request_id}/booking-context` | `api_v1_admin_makerspace_requests_booking_context_destroy` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/requests/{request_id}/event-context` | `api_v1_admin_makerspace_requests_event_context_retrieve` | staff |
| n | PUT | `/admin/makerspace/{makerspace_id}/requests/{request_id}/event-context` | `api_v1_admin_makerspace_requests_event_context_update` | staff |
| n | DELETE | `/admin/makerspace/{makerspace_id}/requests/{request_id}/event-context` | `api_v1_admin_makerspace_requests_event_context_destroy` | staff |
| c | PATCH | `/admin/makerspace/{makerspace_id}/return-policy` | `api_v1_admin_makerspace_return_policy_partial_update` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/schedule` | `api_v1_admin_makerspace_schedule_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/shelf-checks` | `api_v1_admin_makerspace_shelf_checks_retrieve` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/shelf-checks` | `api_v1_admin_makerspace_shelf_checks_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/shelf-pointer/clear` | `api_v1_admin_makerspace_shelf_pointer_clear_create` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/shelf-pointer/coverage` | `api_v1_admin_makerspace_shelf_pointer_coverage_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/shelf-pointer/locations` | `api_v1_admin_makerspace_shelf_pointer_locations_list` | staff |
| n | POST | `/admin/makerspace/{makerspace_id}/shelf-pointer/show` | `api_v1_admin_makerspace_shelf_pointer_show_create` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/spaces/{space_id}/equipment-kits` | `api_v1_admin_makerspace_spaces_equipment_kits_retrieve` | staff |
| n | GET | `/admin/makerspace/{makerspace_id}/spaces/{space_id}/equipment-request-products` | `api_v1_admin_makerspace_spaces_equipment_request_products_retrieve` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/card-designs` | `api_v1_admin_makerspaces_card_designs_list` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/card-designs/titles` | `api_v1_admin_makerspaces_card_designs_titles_list` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/card-number-schemes` | `api_v1_admin_makerspaces_card_number_schemes_retrieve` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/card-number-schemes` | `api_v1_admin_makerspaces_card_number_schemes_update` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/card-number-schemes/titles/{title_id}` | `api_v1_admin_makerspaces_card_number_schemes_titles_update` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/card-photo-batches` | `api_v1_admin_makerspaces_card_photo_batches_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}` | `api_v1_admin_makerspaces_card_photo_batches_retrieve` | staff |
| n | DELETE | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}` | `api_v1_admin_makerspaces_card_photo_batches_destroy` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}/apply` | `api_v1_admin_makerspaces_card_photo_batches_apply_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}/files` | `api_v1_admin_makerspaces_card_photo_batches_files_create` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/card-photo-batches/{batch_id}/items/{item_id}` | `api_v1_admin_makerspaces_card_photo_batches_items_partial_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/card-templates` | `api_v1_admin_makerspaces_card_templates_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/card-templates` | `api_v1_admin_makerspaces_card_templates_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/card-templates/builtin/{key}/{theme}` | `api_v1_admin_makerspaces_card_templates_builtin_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/card-templates/import` | `api_v1_admin_makerspaces_card_templates_import_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/community-policy` | `api_v1_admin_makerspaces_community_policy_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/community-policy` | `api_v1_admin_makerspaces_community_policy_partial_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/day-pass-products` | `api_v1_admin_makerspaces_day_pass_products_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/day-pass-products` | `api_v1_admin_makerspaces_day_pass_products_create` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/day-pass-products/{product_id}` | `api_v1_admin_makerspaces_day_pass_products_partial_update` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/day-pass-products/{product_id}/archive` | `api_v1_admin_makerspaces_day_pass_products_archive_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/events/{event_id}/induction` | `api_v1_admin_makerspaces_events_induction_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/events/{event_id}/induction` | `api_v1_admin_makerspaces_events_induction_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/events/{event_id}/induction/grant` | `api_v1_admin_makerspaces_events_induction_grant_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/grafana` | `api_v1_admin_makerspaces_grafana_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/grafana/bundle` | `api_v1_admin_makerspaces_grafana_bundle_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/grafana/connection` | `api_v1_admin_makerspaces_grafana_connection_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/grafana/connection` | `api_v1_admin_makerspaces_grafana_connection_partial_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/grafana/dashboards/{uid}/embed` | `api_v1_admin_makerspaces_grafana_dashboards_embed_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/grafana/dashboards/{uid}/render` | `api_v1_admin_makerspaces_grafana_dashboards_render_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/grafana/test` | `api_v1_admin_makerspaces_grafana_test_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/grafana/token` | `api_v1_admin_makerspaces_grafana_token_create` | staff |
| n | DELETE | `/admin/makerspaces/{makerspace_id}/grafana/token` | `api_v1_admin_makerspaces_grafana_token_destroy` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guardian-consents/{consent_id}/revoke` | `api_v1_admin_makerspaces_guardian_consents_revoke_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/guardian-terms` | `api_v1_admin_makerspaces_guardian_terms_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guardian-terms` | `api_v1_admin_makerspaces_guardian_terms_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/guest-pass-policy` | `api_v1_admin_makerspaces_guest_pass_policy_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/guest-pass-policy` | `api_v1_admin_makerspaces_guest_pass_policy_partial_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/guest-passes` | `api_v1_admin_makerspaces_guest_passes_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guest-passes` | `api_v1_admin_makerspaces_guest_passes_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guest-passes/{pass_id}/revoke` | `api_v1_admin_makerspaces_guest_passes_revoke_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guest-passes/{pass_id}/waiver` | `api_v1_admin_makerspaces_guest_passes_waiver_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guest-passes/scan` | `api_v1_admin_makerspaces_guest_passes_scan_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/guest-passes/sell` | `api_v1_admin_makerspaces_guest_passes_sell_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/image-adapter` | `api_v1_admin_makerspaces_image_adapter_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/image-adapter` | `api_v1_admin_makerspaces_image_adapter_partial_update` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/image-adapter/test` | `api_v1_admin_makerspaces_image_adapter_test_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/incidents` | `api_v1_admin_makerspaces_incidents_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/incidents` | `api_v1_admin_makerspaces_incidents_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/induction-events` | `api_v1_admin_makerspaces_induction_events_list` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/issues` | `api_v1_admin_makerspaces_issues_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/join-requests/{id}/request-changes` | `api_v1_admin_makerspaces_join_requests_request_changes_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-access` | `api_v1_admin_makerspaces_machine_access_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-access` | `api_v1_admin_makerspaces_machine_access_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-access/candidates` | `api_v1_admin_makerspaces_machine_access_candidates_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-bookings` | `api_v1_admin_makerspaces_machine_bookings_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-jobs/{id}/consumables` | `api_v1_admin_makerspaces_machine_jobs_consumables_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-jobs/{id}/consumables` | `api_v1_admin_makerspaces_machine_jobs_consumables_create` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/machine-service/consumable-pools` | `api_v1_admin_makerspaces_machine_service_consumable_pools_list` | staff |
| c | POST | `/admin/makerspaces/{makerspace_id}/machine-service/consumable-pools` | `api_v1_admin_makerspaces_machine_service_consumable_pools_create` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/machine-service/typed-manual-usage` | `api_v1_admin_makerspaces_machine_service_typed_manual_usage_list` | staff |
| c | POST | `/admin/makerspaces/{makerspace_id}/machine-service/typed-manual-usage` | `api_v1_admin_makerspaces_machine_service_typed_manual_usage_create` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/machine-sessions` | `api_v1_admin_makerspaces_machine_sessions_list` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-type-templates` | `api_v1_admin_makerspaces_machine_type_templates_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-type-templates` | `api_v1_admin_makerspaces_machine_type_templates_create` | staff |
| n | DELETE | `/admin/makerspaces/{makerspace_id}/machine-type-templates/{key}` | `api_v1_admin_makerspaces_machine_type_templates_destroy` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-type-templates/{key}/apply` | `api_v1_admin_makerspaces_machine_type_templates_apply_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumable-stock` | `api_v1_admin_makerspaces_machine_types_consumable_stock_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables` | `api_v1_admin_makerspaces_machine_types_consumables_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables` | `api_v1_admin_makerspaces_machine_types_consumables_create` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables/{id}` | `api_v1_admin_makerspaces_machine_types_consumables_partial_update` | staff |
| n | DELETE | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/consumables/{id}` | `api_v1_admin_makerspaces_machine_types_consumables_destroy` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents` | `api_v1_admin_makerspaces_machine_types_documents_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents` | `api_v1_admin_makerspaces_machine_types_documents_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents/{id}` | `api_v1_admin_makerspaces_machine_types_documents_retrieve` | staff |
| n | DELETE | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents/{id}` | `api_v1_admin_makerspaces_machine_types_documents_destroy` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/documents/presign` | `api_v1_admin_makerspaces_machine_types_documents_presign_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/setup` | `api_v1_admin_makerspaces_machine_types_setup_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/setup` | `api_v1_admin_makerspaces_machine_types_setup_partial_update` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/machine-types/{type_id}/setup/apply-booking-defaults` | `api_v1_admin_makerspaces_machine_types_setup_apply_booking_defaults_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/member-import-reviews` | `api_v1_admin_makerspaces_member_import_reviews_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-import-reviews/{imported_id}/approve` | `api_v1_admin_makerspaces_member_import_reviews_approve_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-import-reviews/{imported_id}/reject` | `api_v1_admin_makerspaces_member_import_reviews_reject_create` | staff |
| r | GET | `/admin/makerspaces/{makerspace_id}/member-register` | `api_v1_admin_makerspaces_member_register_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-register/bulk` | `api_v1_admin_makerspaces_member_register_bulk_create` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/member-unit-levels` | `api_v1_admin_makerspaces_member_unit_levels_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/member-units` | `api_v1_admin_makerspaces_member_units_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-units` | `api_v1_admin_makerspaces_member_units_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/member-units/{id}` | `api_v1_admin_makerspaces_member_units_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/member-units/{id}` | `api_v1_admin_makerspaces_member_units_partial_update` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-units/{id}/archive` | `api_v1_admin_makerspaces_member_units_archive_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-units/{id}/move` | `api_v1_admin_makerspaces_member_units_move_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/member-units/{id}/restore` | `api_v1_admin_makerspaces_member_units_restore_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/members/{user_id}/activity` | `api_v1_admin_makerspaces_members_activity_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/membership-plans/{plan_id}/units` | `api_v1_admin_makerspaces_membership_plans_units_retrieve` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/membership-plans/{plan_id}/units` | `api_v1_admin_makerspaces_membership_plans_units_update` | staff |
| c | PUT | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/machine-scope` | `api_v1_admin_makerspaces_memberships_machine_scope_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/unit` | `api_v1_admin_makerspaces_memberships_unit_retrieve` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/memberships/{membership_id}/unit` | `api_v1_admin_makerspaces_memberships_unit_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/minors` | `api_v1_admin_makerspaces_minors_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/minors` | `api_v1_admin_makerspaces_minors_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/clear` | `api_v1_admin_makerspaces_minors_clear_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/consents` | `api_v1_admin_makerspaces_minors_consents_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/minors/{profile_id}/consents` | `api_v1_admin_makerspaces_minors_consents_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/refund-cases/bulk/{decision}` | `api_v1_admin_makerspaces_refund_cases_bulk_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/requests/{request_id}/repairs` | `api_v1_admin_makerspaces_requests_repairs_retrieve` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/requests/{request_id}/repairs` | `api_v1_admin_makerspaces_requests_repairs_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/room-outages/impact` | `api_v1_admin_makerspaces_room_outages_impact_retrieve` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/saved-views` | `api_v1_admin_makerspaces_saved_views_list` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/service-state` | `api_v1_admin_makerspaces_service_state_list` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/shop/event-offers/` | `api_v1_admin_makerspaces_shop_event_offers_list` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/shop/event-offers/{event_id}/` | `api_v1_admin_makerspaces_shop_event_offers_update` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/shop/orders/` | `api_v1_admin_makerspaces_shop_orders_retrieve` | staff |
| c | GET | `/admin/makerspaces/{makerspace_id}/shop/products/` | `api_v1_admin_makerspaces_shop_products_list` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/staff-card-design` | `api_v1_admin_makerspaces_staff_card_design_retrieve` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/staff-card-jobs` | `api_v1_admin_makerspaces_staff_card_jobs_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/staff-card-jobs` | `api_v1_admin_makerspaces_staff_card_jobs_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/staff-card-jobs/preview` | `api_v1_admin_makerspaces_staff_card_jobs_preview_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/staff-cards` | `api_v1_admin_makerspaces_staff_cards_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/staff-cards` | `api_v1_admin_makerspaces_staff_cards_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/staff-cards/bulk-issue` | `api_v1_admin_makerspaces_staff_cards_bulk_issue_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/staff-cards/settings` | `api_v1_admin_makerspaces_staff_cards_settings_retrieve` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/staff-cards/settings` | `api_v1_admin_makerspaces_staff_cards_settings_update` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/staff-roles/bulk-invite/` | `api_v1_admin_makerspaces_staff_roles_bulk_invite_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/staff/{membership_id}/unit-scope` | `api_v1_admin_makerspaces_staff_unit_scope_retrieve` | staff |
| n | PUT | `/admin/makerspaces/{makerspace_id}/staff/{membership_id}/unit-scope` | `api_v1_admin_makerspaces_staff_unit_scope_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/telemetry` | `api_v1_admin_makerspaces_telemetry_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/telemetry` | `api_v1_admin_makerspaces_telemetry_partial_update` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/volunteer-credits` | `api_v1_admin_makerspaces_volunteer_credits_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/volunteer-credits/{credit_id}/void` | `api_v1_admin_makerspaces_volunteer_credits_void_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_admin_makerspaces_volunteer_hours_list` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_admin_makerspaces_volunteer_hours_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/volunteer-hours/{entry_id}/decide` | `api_v1_admin_makerspaces_volunteer_hours_decide_create` | staff |
| n | POST | `/admin/makerspaces/{makerspace_id}/volunteer-hours/import-event-shifts` | `api_v1_admin_makerspaces_volunteer_hours_import_event_shifts_create` | staff |
| n | GET | `/admin/makerspaces/{makerspace_id}/wallet-credentials` | `api_v1_admin_makerspaces_wallet_credentials_retrieve` | staff |
| n | PATCH | `/admin/makerspaces/{makerspace_id}/wallet-credentials` | `api_v1_admin_makerspaces_wallet_credentials_partial_update` | staff |
| c | GET | `/admin/member-cards/{id}/download` | `api_v1_admin_member_cards_download_retrieve` | staff |
| n | GET | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_retrieve` | staff |
| n | POST | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_create` | staff |
| n | PATCH | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_partial_update` | staff |
| n | DELETE | `/admin/member-cards/{id}/photo-cutout` | `api_v1_admin_member_cards_photo_cutout_destroy` | staff |
| n | GET | `/admin/member-cards/{id}/print-face` | `api_v1_admin_member_cards_print_face_retrieve` | staff |
| c | GET | `/admin/memberships` | `api_v1_admin_memberships_retrieve` | staff |
| n | GET | `/admin/organization-reviews/` | `api_v1_admin_organization_reviews_retrieve` | staff |
| c | GET | `/admin/organizations/{organization_id}/analytics/{report_key}` | `api_v1_admin_organizations_analytics_retrieve` | staff |
| n | GET | `/admin/organizations/{organization_id}/card-designs/member-cards` | `api_v1_admin_organizations_card_designs_member_cards_retrieve` | staff |
| n | POST | `/admin/organizations/{organization_id}/card-designs/member-cards` | `api_v1_admin_organizations_card_designs_member_cards_create` | staff |
| c | GET | `/admin/organizations/{organization_id}/id-programmes` | `api_v1_admin_organizations_id_programmes_list` | staff |
| n | GET | `/admin/organizations/{id}/events/insights/` | `api_v1_admin_organizations_events_insights_retrieve` | staff |
| n | GET | `/admin/organizations/{id}/hours-bank/` | `api_v1_admin_organizations_hours_bank_retrieve` | staff |
| n | GET | `/admin/organizations/{id}/hours-bank/{makerspace_id}/ledger/` | `api_v1_admin_organizations_hours_bank_ledger_retrieve` | staff |
| n | GET | `/admin/organizations/{id}/member-rollup/` | `api_v1_admin_organizations_member_rollup_retrieve` | staff |
| n | POST | `/admin/organizations/{id}/resubmit/` | `api_v1_admin_organizations_resubmit_create` | staff |
| n | GET | `/admin/organizations/{id}/review/` | `api_v1_admin_organizations_review_list` | staff |
| n | POST | `/admin/organizations/{id}/review/` | `api_v1_admin_organizations_review_create` | staff |
| n | GET | `/admin/organized-events/attendance/` | `api_v1_admin_organized_events_attendance_retrieve` | staff |
| n | GET | `/admin/platform/admins` | `api_v1_admin_platform_admins_retrieve` | superadmin |
| c | GET | `/admin/platform/analytics/makerspaces/{makerspace_id}/analytics/{report_key}` | `api_v1_admin_platform_analytics_makerspaces_analytics_retrieve` | superadmin |
| c | GET | `/admin/platform/analytics/makerspaces/{makerspace_id}/reports/{report_key}/export` | `api_v1_admin_platform_analytics_makerspaces_reports_export_retrieve` | superadmin |
| c | POST | `/admin/platform/backup-destinations` | `api_v1_admin_platform_backup_destinations_create` | superadmin |
| c | PATCH | `/admin/platform/backup-destinations/{destination_id}` | `api_v1_admin_platform_backup_destinations_partial_update` | superadmin |
| c | POST | `/admin/platform/backup-destinations/{destination_id}/retire` | `api_v1_admin_platform_backup_destinations_retire_create` | superadmin |
| c | POST | `/admin/platform/backup-destinations/{destination_id}/test` | `api_v1_admin_platform_backup_destinations_test_create` | superadmin |
| c | POST | `/admin/platform/backup-destinations/push` | `api_v1_admin_platform_backup_destinations_push_create` | superadmin |
| c | POST | `/admin/platform/backups/{archive_id}/rehydrate` | `api_v1_admin_platform_backups_rehydrate_create` | superadmin |
| n | GET | `/admin/platform/firebase-web-settings` | `api_v1_admin_platform_firebase_web_settings_retrieve` | superadmin |
| n | PATCH | `/admin/platform/firebase-web-settings` | `api_v1_admin_platform_firebase_web_settings_partial_update` | superadmin |
| n | GET | `/admin/platform/grafana` | `api_v1_admin_platform_grafana_retrieve` | superadmin |
| n | GET | `/admin/platform/grafana/bundle` | `api_v1_admin_platform_grafana_bundle_retrieve` | superadmin |
| n | GET | `/admin/platform/grafana/connection` | `api_v1_admin_platform_grafana_connection_retrieve` | superadmin |
| n | PATCH | `/admin/platform/grafana/connection` | `api_v1_admin_platform_grafana_connection_partial_update` | superadmin |
| n | GET | `/admin/platform/grafana/dashboards/{uid}/embed` | `api_v1_admin_platform_grafana_dashboards_embed_retrieve` | superadmin |
| n | GET | `/admin/platform/grafana/dashboards/{uid}/render` | `api_v1_admin_platform_grafana_dashboards_render_retrieve` | superadmin |
| n | POST | `/admin/platform/grafana/test` | `api_v1_admin_platform_grafana_test_create` | superadmin |
| n | POST | `/admin/platform/grafana/token` | `api_v1_admin_platform_grafana_token_create` | superadmin |
| n | DELETE | `/admin/platform/grafana/token` | `api_v1_admin_platform_grafana_token_destroy` | superadmin |
| c | GET | `/admin/platform/hosting-requests` | `api_v1_admin_platform_hosting_requests_list` | superadmin |
| n | GET | `/admin/platform/hosting-switch` | `api_v1_admin_platform_hosting_switch_retrieve` | superadmin |
| n | PUT | `/admin/platform/hosting-switch` | `api_v1_admin_platform_hosting_switch_update` | superadmin |
| n | GET | `/admin/platform/image-adapter` | `api_v1_admin_platform_image_adapter_retrieve` | superadmin |
| n | PATCH | `/admin/platform/image-adapter` | `api_v1_admin_platform_image_adapter_partial_update` | superadmin |
| n | POST | `/admin/platform/image-adapter/test` | `api_v1_admin_platform_image_adapter_test_create` | superadmin |
| n | GET | `/admin/platform/inbox` | `api_v1_admin_platform_inbox_retrieve` | superadmin |
| n | GET | `/admin/platform/legal-pages/{slug}` | `api_v1_admin_platform_legal_pages_retrieve` | superadmin |
| n | PUT | `/admin/platform/legal-pages/{slug}` | `api_v1_admin_platform_legal_pages_update` | superadmin |
| n | DELETE | `/admin/platform/legal-pages/{slug}` | `api_v1_admin_platform_legal_pages_destroy` | superadmin |
| n | GET | `/admin/platform/limit-defaults` | `api_v1_admin_platform_limit_defaults_retrieve` | superadmin |
| n | PUT | `/admin/platform/limit-defaults` | `api_v1_admin_platform_limit_defaults_update` | superadmin |
| n | GET | `/admin/platform/module-defaults` | `api_v1_admin_platform_module_defaults_retrieve` | superadmin |
| n | GET | `/admin/platform/queues` | `api_v1_admin_platform_queues_retrieve` | superadmin |
| n | GET | `/admin/platform/request-limits` | `api_v1_admin_platform_request_limits_list` | superadmin |
| n | PUT | `/admin/platform/request-limits/{scope}` | `api_v1_admin_platform_request_limits_update` | superadmin |
| n | DELETE | `/admin/platform/request-limits/{scope}` | `api_v1_admin_platform_request_limits_destroy` | superadmin |
| n | GET | `/admin/platform/search` | `api_v1_admin_platform_search_retrieve` | superadmin |
| n | GET | `/admin/platform/spaces/{makerspace_id}/hosting-type` | `api_v1_admin_platform_spaces_hosting_type_retrieve` | superadmin |
| n | PUT | `/admin/platform/spaces/{makerspace_id}/hosting-type` | `api_v1_admin_platform_spaces_hosting_type_update` | superadmin |
| n | GET | `/admin/platform/spaces/{makerspace_id}/limits` | `api_v1_admin_platform_spaces_limits_retrieve` | superadmin |
| n | PUT | `/admin/platform/spaces/{makerspace_id}/limits` | `api_v1_admin_platform_spaces_limits_update` | superadmin |
| n | GET | `/admin/platform/spaces/{makerspace_id}/snapshot` | `api_v1_admin_platform_spaces_snapshot_retrieve` | superadmin |
| n | POST | `/admin/platform/spaces/limits-bulk` | `api_v1_admin_platform_spaces_limits_bulk_create` | superadmin |
| n | POST | `/admin/platform/spaces/plan-bulk` | `api_v1_admin_platform_spaces_plan_bulk_create` | superadmin |
| n | GET | `/admin/platform/telemetry` | `api_v1_admin_platform_telemetry_retrieve` | superadmin |
| n | PATCH | `/admin/platform/telemetry` | `api_v1_admin_platform_telemetry_partial_update` | superadmin |
| n | GET | `/admin/platform/wallet-credentials` | `api_v1_admin_platform_wallet_credentials_retrieve` | superadmin |
| n | PATCH | `/admin/platform/wallet-credentials` | `api_v1_admin_platform_wallet_credentials_partial_update` | superadmin |
| c | GET | `/admin/qr-print-batches/{id}` | `api_v1_admin_qr_print_batches_retrieve` | staff |
| c | GET | `/admin/qr-print-batches/{id}/download` | `api_v1_admin_qr_print_batches_download_retrieve` | staff |
| c | GET | `/admin/qr/{id}/print` | `api_v1_admin_qr_print_retrieve` | staff |
| c | POST | `/admin/qr/{id}/revoke` | `api_v1_admin_qr_revoke_create` | staff |
| c | POST | `/admin/qr/boxes` | `api_v1_admin_qr_boxes_create` | staff |
| c | POST | `/admin/qr/containers` | `api_v1_admin_qr_containers_create` | staff |
| n | POST | `/admin/qr/external` | `api_v1_admin_qr_external_create` | staff |
| c | POST | `/admin/qr/resolve` | `api_v1_admin_qr_resolve_create` | staff |
| c | POST | `/admin/qr/scan` | `api_v1_admin_qr_scan_create` | staff |
| c | POST | `/admin/qr/tools` | `api_v1_admin_qr_tools_create` | staff |
| c | GET | `/admin/reports/{report_key}/export` | `api_v1_admin_reports_export_retrieve` | staff |
| n | GET | `/admin/shelf-checks/{id}` | `api_v1_admin_shelf_checks_retrieve` | staff |
| c | POST | `/admin/shop/orders/{id}/collect/` | `api_v1_admin_shop_orders_collect_create` | staff |
| n | POST | `/admin/shop/orders/{id}/move-pickup-to-space/` | `api_v1_admin_shop_orders_move_pickup_to_space_create` | staff |
| c | POST | `/admin/spaces/{id}/bookings/` | `api_v1_admin_spaces_bookings_create` | staff |
| n | GET | `/admin/spaces/{id}/bookings/availability/` | `api_v1_admin_spaces_bookings_availability_retrieve` | staff |
| n | POST | `/admin/spaces/{id}/bookings/quote/` | `api_v1_admin_spaces_bookings_quote_create` | staff |
| n | GET | `/admin/spaces/{id}/bookings/readiness/` | `api_v1_admin_spaces_bookings_readiness_retrieve` | staff |
| n | POST | `/admin/spaces/{id}/organization-bookings/` | `api_v1_admin_spaces_organization_bookings_create` | staff |
| n | GET | `/admin/spaces/{id}/organization-bookings/choices/` | `api_v1_admin_spaces_organization_bookings_choices_list` | staff |
| n | GET | `/admin/staff-cards/{id}` | `api_v1_admin_staff_cards_retrieve` | staff |
| n | GET | `/admin/staff-cards/{id}/download` | `api_v1_admin_staff_cards_download_retrieve` | staff |
| n | GET | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_retrieve` | staff |
| n | POST | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_create` | staff |
| n | PATCH | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_partial_update` | staff |
| n | DELETE | `/admin/staff-cards/{id}/photo-cutout` | `api_v1_admin_staff_cards_photo_cutout_destroy` | staff |
| n | GET | `/admin/staff-cards/{id}/print-face` | `api_v1_admin_staff_cards_print_face_retrieve` | staff |
| n | POST | `/admin/staff-cards/{id}/reissue` | `api_v1_admin_staff_cards_reissue_create` | staff |
| n | POST | `/admin/staff-cards/{id}/revoke` | `api_v1_admin_staff_cards_revoke_create` | staff |
| c | POST | `/admin/users/{id}/reset-password` | `api_v1_admin_users_reset_password_create` | staff |
| c | POST | `/admin/users/{id}/restore-access` | `api_v1_admin_users_restore_access_create` | staff |
| c | POST | `/admin/users/{id}/restrict` | `api_v1_admin_users_restrict_create` | staff |
| c | GET | `/admin/users/booking-managers` | `api_v1_admin_users_booking_managers_list` | staff |
| c | POST | `/admin/users/booking-managers` | `api_v1_admin_users_booking_managers_create` | staff |
| c | GET | `/admin/users/event-managers` | `api_v1_admin_users_event_managers_list` | staff |
| c | POST | `/admin/users/event-managers` | `api_v1_admin_users_event_managers_create` | staff |
| c | GET | `/admin/users/handover` | `api_v1_admin_users_handover_list` | staff |
| c | POST | `/admin/users/handover` | `api_v1_admin_users_handover_create` | staff |
| c | GET | `/admin/users/inventory-managers` | `api_v1_admin_users_inventory_managers_list` | staff |
| c | POST | `/admin/users/inventory-managers` | `api_v1_admin_users_inventory_managers_create` | staff |
| c | GET | `/admin/users/machine-managers` | `api_v1_admin_users_machine_managers_list` | staff |
| c | POST | `/admin/users/machine-managers` | `api_v1_admin_users_machine_managers_create` | staff |
| c | GET | `/admin/users/space-managers` | `api_v1_admin_users_space_managers_list` | staff |
| c | POST | `/admin/users/space-managers` | `api_v1_admin_users_space_managers_create` | staff |
| n | GET | `/auth/browser-state` | `api_v1_auth_browser_state_retrieve` | member |
| c | POST | `/auth/claim/redeem` | `api_v1_auth_claim_redeem_create` | member |
| c | DELETE | `/auth/phone` | `api_v1_auth_phone_destroy` | member |
| n | POST | `/auth/social/github/link/authorize` | `api_v1_auth_social_github_link_authorize_create` | member |
| n | POST | `/auth/social/link/callback` | `api_v1_auth_social_link_callback_create` | member |
| n | POST | `/auth/social/oidc/{slug}/link/authorize` | `api_v1_auth_social_oidc_link_authorize_create` | member |
| c | GET | `/backups/selfhost-moves/{id}/{token}` | `api_v1_backups_selfhost_moves_retrieve` | member |
| n | POST | `/device/adapter/v1/access/authorize` | `api_v1_device_adapter_v1_access_authorize_create` | device-adapter |
| n | GET | `/device/adapter/v1/access/cache` | `api_v1_device_adapter_v1_access_cache_retrieve` | device-adapter |
| n | POST | `/device/adapter/v1/access/offline-decisions` | `api_v1_device_adapter_v1_access_offline_decisions_create` | device-adapter |
| n | POST | `/device/adapter/v1/artifacts` | `api_v1_device_adapter_v1_artifacts_create` | device-adapter |
| n | POST | `/device/adapter/v1/artifacts/{id}/complete` | `api_v1_device_adapter_v1_artifacts_complete_create` | device-adapter |
| n | GET | `/device/adapter/v1/bindings` | `api_v1_device_adapter_v1_bindings_retrieve` | device-adapter |
| n | POST | `/device/adapter/v1/commands/{id}/ack` | `api_v1_device_adapter_v1_commands_ack_create` | device-adapter |
| n | POST | `/device/adapter/v1/commands/lease` | `api_v1_device_adapter_v1_commands_lease_create` | device-adapter |
| n | GET | `/device/adapter/v1/config` | `api_v1_device_adapter_v1_config_retrieve` | device-adapter |
| n | POST | `/device/adapter/v1/config/ack` | `api_v1_device_adapter_v1_config_ack_create` | device-adapter |
| n | POST | `/device/adapter/v1/events` | `api_v1_device_adapter_v1_events_create` | device-adapter |
| n | POST | `/device/adapter/v1/hello` | `api_v1_device_adapter_v1_hello_create` | device-adapter |
| n | POST | `/device/adapter/v1/jobs/{id}/ack` | `api_v1_device_adapter_v1_jobs_ack_create` | device-adapter |
| n | GET | `/device/adapter/v1/jobs/{id}/file` | `api_v1_device_adapter_v1_jobs_file_retrieve` | device-adapter |
| n | POST | `/device/adapter/v1/jobs/{id}/progress` | `api_v1_device_adapter_v1_jobs_progress_create` | device-adapter |
| n | POST | `/device/adapter/v1/jobs/{id}/report` | `api_v1_device_adapter_v1_jobs_report_create` | device-adapter |
| n | POST | `/device/adapter/v1/jobs/lease` | `api_v1_device_adapter_v1_jobs_lease_create` | device-adapter |
| n | POST | `/device/adapter/v1/kiosk/sessions` | `api_v1_device_adapter_v1_kiosk_sessions_create` | device-adapter |
| n | DELETE | `/device/adapter/v1/kiosk/sessions/{sid}` | `api_v1_device_adapter_v1_kiosk_sessions_destroy` | device-adapter |
| n | POST | `/device/adapter/v1/kiosk/sessions/{sid}/evidence` | `api_v1_device_adapter_v1_kiosk_sessions_evidence_create` | device-adapter |
| n | POST | `/device/adapter/v1/kiosk/sessions/{sid}/issue` | `api_v1_device_adapter_v1_kiosk_sessions_issue_create` | device-adapter |
| n | POST | `/device/adapter/v1/kiosk/sessions/{sid}/return` | `api_v1_device_adapter_v1_kiosk_sessions_return_create` | device-adapter |
| n | POST | `/device/adapter/v1/kiosk/sessions/{sid}/scan` | `api_v1_device_adapter_v1_kiosk_sessions_scan_create` | device-adapter |
| n | POST | `/device/adapter/v1/media/{watch_id}/recording` | `api_v1_device_adapter_v1_media_recording_create` | device-adapter |
| n | GET | `/device/adapter/v1/media/{watch_id}/signal` | `api_v1_device_adapter_v1_media_signal_retrieve` | device-adapter |
| n | POST | `/device/adapter/v1/media/{watch_id}/signal` | `api_v1_device_adapter_v1_media_signal_create` | device-adapter |
| n | POST | `/device/adapter/v1/media/{watch_id}/snapshot` | `api_v1_device_adapter_v1_media_snapshot_create` | device-adapter |
| n | POST | `/device/adapter/v1/sessions/{id}/stop` | `api_v1_device_adapter_v1_sessions_stop_create` | device-adapter |
| n | POST | `/device/adapter/v1/sessions/start` | `api_v1_device_adapter_v1_sessions_start_create` | device-adapter |
| n | POST | `/device/adapter/v1/status` | `api_v1_device_adapter_v1_status_create` | device-adapter |
| n | GET | `/device/adapter/v1/time` | `api_v1_device_adapter_v1_time_retrieve` | device-adapter |
| n | POST | `/device/adapter/v1/usage` | `api_v1_device_adapter_v1_usage_create` | device-adapter |
| c | GET | `/discover/{kind}/` | `api_v1_discover_retrieve` | member |
| n | GET | `/discover/events/organizers/` | `api_v1_discover_events_organizers_retrieve` | member |
| n | GET | `/discover/legal/{page}/` | `api_v1_discover_legal_retrieve` | member |
| n | POST | `/event-checkin-stations/{public_token}/badge-receipts/` | `api_v1_event_checkin_stations_badge_receipts_create` | display/station/provider |
| n | GET | `/event-checkin-stations/{public_token}/badge/{registration_id}/` | `api_v1_event_checkin_stations_badge_retrieve` | display/station/provider |
| n | GET | `/handles/check` | `api_v1_handles_check_retrieve` | member |
| c | POST | `/integrations/push/devices` | `api_v1_integrations_push_devices_create` | member |
| n | GET | `/member/adapter-artifacts/{id}/url` | `api_v1_member_adapter_artifacts_url_retrieve` | member |
| n | GET | `/member/adapter-artifacts/requests/{request_id}` | `api_v1_member_adapter_artifacts_requests_retrieve` | member |
| n | GET | `/member/adapter-detections/requests/{request_id}` | `api_v1_member_adapter_detections_requests_retrieve` | member |
| n | DELETE | `/member/adapter-watch/{id}` | `api_v1_member_adapter_watch_destroy` | member |
| n | GET | `/member/adapter-watch/{id}/frame` | `api_v1_member_adapter_watch_frame_retrieve` | member |
| n | GET | `/member/adapter-watch/{id}/signal` | `api_v1_member_adapter_watch_signal_retrieve` | member |
| n | POST | `/member/adapter-watch/{id}/signal` | `api_v1_member_adapter_watch_signal_create` | member |
| n | POST | `/member/adapter-watch/{id}/talk` | `api_v1_member_adapter_watch_talk_create` | member |
| n | POST | `/member/adapter-watch/requests/{request_id}` | `api_v1_member_adapter_watch_requests_create` | member |
| n | GET | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_retrieve` | member |
| n | POST | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_create` | member |
| n | PUT | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_update` | member |
| n | PATCH | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_partial_update` | member |
| n | DELETE | `/member/cards/{kind}/{card_id}/photo/cutout` | `api_v1_member_cards_photo_cutout_destroy` | member |
| n | GET | `/member/event-payouts/{obligation_id}/payee-files/` | `api_v1_member_event_payouts_payee_files_list` | member |
| c | POST | `/member/issues` | `api_v1_member_issues_create` | member |
| n | POST | `/member/machine-jobs/{id}/consumables` | `api_v1_member_machine_jobs_consumables_create` | member |
| c | GET | `/member/machine-sessions` | `api_v1_member_machine_sessions_list` | member |
| c | POST | `/member/machine-sessions/{id}/stop` | `api_v1_member_machine_sessions_stop_create` | member |
| n | GET | `/member/machine-type-documents/{id}/url` | `api_v1_member_machine_type_documents_url_retrieve` | member |
| c | GET | `/member/machines/{machine_id}/session` | `api_v1_member_machines_session_retrieve` | member |
| c | POST | `/member/machines/{machine_id}/sessions/start` | `api_v1_member_machines_sessions_start_create` | member |
| n | POST | `/member/machines/{machine_id}/supervised-sessions` | `api_v1_member_machines_supervised_sessions_create` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/admission/photo` | `api_v1_member_makerspaces_admission_photo_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/allowances` | `api_v1_member_makerspaces_allowances_retrieve` | member |
| c | GET | `/member/makerspaces/{makerspace_id}/borrowing-history` | `api_v1_member_makerspaces_borrowing_history_list` | member |
| c | GET | `/member/makerspaces/{makerspace_id}/certifications` | `api_v1_member_makerspaces_certifications_retrieve` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/day-passes` | `api_v1_member_makerspaces_day_passes_list` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/day-passes/{product_id}/purchase` | `api_v1_member_makerspaces_day_passes_purchase_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/event-registrations/{id}/equipment/` | `api_v1_member_makerspaces_event_registrations_equipment_retrieve` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/decline-request/` | `api_v1_member_makerspaces_events_teams_decline_request_create` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/handover/` | `api_v1_member_makerspaces_events_teams_handover_create` | member |
| c | POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/leave/` | `api_v1_member_makerspaces_events_teams_leave_create` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/events/{id}/teams/{team_id}/remove-member/` | `api_v1_member_makerspaces_events_teams_remove_member_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/guardian-consents` | `api_v1_member_makerspaces_guardian_consents_retrieve` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/guardian-consents/{profile_id}/revoke` | `api_v1_member_makerspaces_guardian_consents_revoke_create` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/guardian-consents/{profile_id}/sign` | `api_v1_member_makerspaces_guardian_consents_sign_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/guest-passes` | `api_v1_member_makerspaces_guest_passes_retrieve` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/guest-passes/{pass_id}/accept-waiver` | `api_v1_member_makerspaces_guest_passes_accept_waiver_create` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/guest-passes/{pass_id}/wallet/{platform}` | `api_v1_member_makerspaces_guest_passes_wallet_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored` | `api_v1_member_makerspaces_guest_passes_sponsored_list` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored` | `api_v1_member_makerspaces_guest_passes_sponsored_create` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/guest-passes/sponsored/{pass_id}/revoke` | `api_v1_member_makerspaces_guest_passes_sponsored_revoke_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/incidents` | `api_v1_member_makerspaces_incidents_retrieve` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/incidents` | `api_v1_member_makerspaces_incidents_create` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/join-prefill` | `api_v1_member_makerspaces_join_prefill_retrieve` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/machine-access` | `api_v1_member_makerspaces_machine_access_retrieve` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/machine-types/{type_id}/guide` | `api_v1_member_makerspaces_machine_types_guide_retrieve` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/machine-use/events/` | `api_v1_member_makerspaces_machine_use_events_list` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/machines` | `api_v1_member_makerspaces_machines_retrieve` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/my-guardian-consent` | `api_v1_member_makerspaces_my_guardian_consent_retrieve` | member |
| c | POST | `/member/makerspaces/{makerspace_id}/payments/{payment_id}/checkout` | `api_v1_member_makerspaces_payments_checkout_create` | member |
| c | GET | `/member/makerspaces/{makerspace_id}/profile` | `api_v1_member_makerspaces_profile_retrieve` | member |
| c | PUT | `/member/makerspaces/{makerspace_id}/profile` | `api_v1_member_makerspaces_profile_update` | member |
| c | PATCH | `/member/makerspaces/{makerspace_id}/profile` | `api_v1_member_makerspaces_profile_partial_update` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/profile/achievements` | `api_v1_member_makerspaces_profile_achievements_list` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/profile/achievements` | `api_v1_member_makerspaces_profile_achievements_create` | member |
| n | PATCH | `/member/makerspaces/{makerspace_id}/profile/achievements/{id}` | `api_v1_member_makerspaces_profile_achievements_partial_update` | member |
| n | DELETE | `/member/makerspaces/{makerspace_id}/profile/achievements/{id}` | `api_v1_member_makerspaces_profile_achievements_destroy` | member |
| c | POST | `/member/makerspaces/{makerspace_id}/profile/handle` | `api_v1_member_makerspaces_profile_handle_create` | member |
| c | DELETE | `/member/makerspaces/{makerspace_id}/profile/handle` | `api_v1_member_makerspaces_profile_handle_destroy` | member |
| c | POST | `/member/makerspaces/{makerspace_id}/profile/image` | `api_v1_member_makerspaces_profile_image_create` | member |
| c | PUT | `/member/makerspaces/{makerspace_id}/profile/image` | `api_v1_member_makerspaces_profile_image_update` | member |
| c | DELETE | `/member/makerspaces/{makerspace_id}/profile/image` | `api_v1_member_makerspaces_profile_image_destroy` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/profile/project-import` | `api_v1_member_makerspaces_profile_project_import_list` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/profile/project-import` | `api_v1_member_makerspaces_profile_project_import_create` | member |
| c | GET | `/member/makerspaces/{makerspace_id}/profile/timeline` | `api_v1_member_makerspaces_profile_timeline_list` | member |
| c | POST | `/member/makerspaces/{makerspace_id}/profile/timeline` | `api_v1_member_makerspaces_profile_timeline_create` | member |
| c | GET | `/member/makerspaces/{makerspace_id}/profile/timeline/{id}` | `api_v1_member_makerspaces_profile_timeline_retrieve` | member |
| c | PATCH | `/member/makerspaces/{makerspace_id}/profile/timeline/{id}` | `api_v1_member_makerspaces_profile_timeline_partial_update` | member |
| c | DELETE | `/member/makerspaces/{makerspace_id}/profile/timeline/{id}` | `api_v1_member_makerspaces_profile_timeline_destroy` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/supervised-sessions` | `api_v1_member_makerspaces_supervised_sessions_retrieve` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/volunteer-credits` | `api_v1_member_makerspaces_volunteer_credits_list` | member |
| n | GET | `/member/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_member_makerspaces_volunteer_hours_list` | member |
| n | POST | `/member/makerspaces/{makerspace_id}/volunteer-hours` | `api_v1_member_makerspaces_volunteer_hours_create` | member |
| c | POST | `/member/organizations/{id}/leave/` | `api_v1_member_organizations_leave_create` | member |
| n | GET | `/member/profile` | `api_v1_member_profile_retrieve` | member |
| n | PUT | `/member/profile` | `api_v1_member_profile_update` | member |
| n | PATCH | `/member/profile` | `api_v1_member_profile_partial_update` | member |
| n | GET | `/member/profile/achievements` | `api_v1_member_profile_achievements_list` | member |
| n | POST | `/member/profile/achievements` | `api_v1_member_profile_achievements_create` | member |
| n | PATCH | `/member/profile/achievements/{id}` | `api_v1_member_profile_achievements_partial_update` | member |
| n | DELETE | `/member/profile/achievements/{id}` | `api_v1_member_profile_achievements_destroy` | member |
| n | POST | `/member/profile/handle` | `api_v1_member_profile_handle_create` | member |
| n | DELETE | `/member/profile/handle` | `api_v1_member_profile_handle_destroy` | member |
| n | POST | `/member/profile/image` | `api_v1_member_profile_image_create` | member |
| n | PUT | `/member/profile/image` | `api_v1_member_profile_image_update` | member |
| n | DELETE | `/member/profile/image` | `api_v1_member_profile_image_destroy` | member |
| n | GET | `/member/profile/project-import` | `api_v1_member_profile_project_import_list` | member |
| n | POST | `/member/profile/project-import` | `api_v1_member_profile_project_import_create` | member |
| n | GET | `/member/profile/timeline` | `api_v1_member_profile_timeline_list` | member |
| n | POST | `/member/profile/timeline` | `api_v1_member_profile_timeline_create` | member |
| n | GET | `/member/profile/timeline/{id}` | `api_v1_member_profile_timeline_retrieve` | member |
| n | PATCH | `/member/profile/timeline/{id}` | `api_v1_member_profile_timeline_partial_update` | member |
| n | DELETE | `/member/profile/timeline/{id}` | `api_v1_member_profile_timeline_destroy` | member |
| r | GET | `/member/shop/orders/` | `api_v1_member_shop_orders_list` | member |
| r | GET | `/member/shop/orders/{id}/` | `api_v1_member_shop_orders_retrieve` | member |
| n | GET | `/member/supervised-sessions/{id}` | `api_v1_member_supervised_sessions_retrieve` | member |
| n | POST | `/member/supervised-sessions/{id}/close` | `api_v1_member_supervised_sessions_close_create` | member |
| n | GET | `/member/supervised-sessions/{id}/people` | `api_v1_member_supervised_sessions_people_retrieve` | member |
| n | POST | `/member/supervised-sessions/{id}/supervisees` | `api_v1_member_supervised_sessions_supervisees_create` | member |
| n | DELETE | `/member/supervised-sessions/{id}/supervisees/{user_id}` | `api_v1_member_supervised_sessions_supervisees_destroy` | member |
| n | POST | `/member/supervised-sessions/{id}/uses` | `api_v1_member_supervised_sessions_uses_create` | member |
| n | POST | `/member/supervised-uses/{id}/end` | `api_v1_member_supervised_uses_end_create` | member |
| n | PATCH | `/memberships/requests/{id}` | `api_v1_memberships_requests_partial_update` | member |
| n | POST | `/notifications/browser-firebase/{makerspace_id}/challenge` | `api_v1_notifications_browser_firebase_challenge_create` | member |
| n | DELETE | `/notifications/browser-firebase/{makerspace_id}/challenge` | `api_v1_notifications_browser_firebase_challenge_destroy` | member |
| n | GET | `/notifications/browser-firebase/{makerspace_id}/config` | `api_v1_notifications_browser_firebase_config_retrieve` | member |
| n | POST | `/notifications/browser-firebase/{makerspace_id}/confirm` | `api_v1_notifications_browser_firebase_confirm_create` | member |
| n | POST | `/notifications/browser-firebase/{makerspace_id}/may-resume` | `api_v1_notifications_browser_firebase_space_may_resume_create` | member |
| n | POST | `/notifications/browser-firebase/may-resume` | `api_v1_notifications_browser_firebase_may_resume_create` | member |
| c | GET | `/notifications/inbox/{makerspace_id}` | `api_v1_notifications_inbox_retrieve` | member |
| n | GET | `/notifications/inbox/{makerspace_id}/families` | `api_v1_notifications_inbox_families_retrieve` | member |
| n | GET | `/notifications/unsubscribe/{token}` | `api_v1_notifications_unsubscribe_retrieve` | member |
| c | GET | `/payments/connect/callback` | `api_v1_payments_connect_callback_retrieve` | member |
| n | GET | `/profiles/by-account/{user_id}/` | `api_v1_profiles_by_account_retrieve` | member |
| c | GET | `/public/{makerspace_slug}/bookings/calendar/{raw_token}.ics` | `api_v1_public_bookings_calendar_.ics_retrieve` | public |
| c | GET | `/public/{makerspace_slug}/calendar/mine/{raw_token}.ics` | `api_v1_public_calendar_mine_.ics_retrieve` | public |
| n | GET | `/public/{makerspace_slug}/day-passes` | `api_v1_public_day_passes_list` | public |
| c | GET | `/public/{makerspace_slug}/donations` | `api_v1_public_donations_retrieve` | public |
| n | GET | `/public/{makerspace_slug}/equipment-kits/` | `api_v1_public_equipment_kits_list` | public |
| n | GET | `/public/{makerspace_slug}/equipment-kits/{kit_id}/` | `api_v1_public_equipment_kit_retrieve` | public |
| c | POST | `/public/{makerspace_slug}/machine-service/3d-printer/requests` | `api_v1_public_machine_service_3d_printer_requests_create` | public |
| c | POST | `/public/{makerspace_slug}/machine-service/3d-printer/uploads` | `api_v1_public_machine_service_3d_printer_uploads_create` | public |
| n | GET | `/public/{makerspace_slug}/member-units` | `api_v1_public_member_units_retrieve` | public |
| c | POST | `/public/{makerspace_slug}/my-bookings/{public_token}/cancel/` | `api_v1_public_my_bookings_cancel_create` | public |
| n | POST | `/public/{makerspace_slug}/requests/contextual` | `api_v1_public_requests_contextual_create` | public |
| c | POST | `/public/{makerspace_slug}/spaces/{public_token}/book/` | `api_v1_public_spaces_book_create` | public |
| c | POST | `/public/{makerspace_slug}/tools/checkout` | `api_v1_public_tools_checkout_create` | public |
| c | POST | `/public/{makerspace_slug}/tools/return` | `api_v1_public_tools_return_create` | public |
| c | GET | `/public/event-programmes/{public_token}/results/` | `api_v1_public_event_programmes_results_retrieve` | public |
| n | GET | `/public/m/{makerspace_slug}/shop/events/{public_token}/offers/` | `api_v1_public_m_shop_events_offers_retrieve` | public |
| c | POST | `/public/m/{makerspace_slug}/shop/orders/` | `api_v1_public_m_shop_orders_create` | public |
| c | GET | `/public/machine-service/3d-printer/requests/{public_token}/status` | `api_v1_public_machine_service_3d_printer_requests_status_retrieve` | public |
| c | GET | `/public/machine-service/requests/{public_token}/status` | `api_v1_public_machine_service_requests_status_retrieve` | public |
| n | GET | `/public/makerspaces/{makerspace_slug}/machines/now/` | `api_v1_public_makerspaces_machines_now_retrieve` | public |
| n | GET | `/public/makerspaces/{makerspace_slug}/presence/here-now/` | `api_v1_public_makerspaces_presence_here_now_retrieve` | public |
| n | GET | `/public/makerspaces/{makerspace_slug}/presence/now-config/` | `api_v1_public_makerspaces_presence_now_config_retrieve` | public |
| n | GET | `/public/organizations/` | `api_v1_public_organizations_list` | public |
| r | GET | `/public/organizations/{slug}/` | `api_v1_public_organizations_retrieve` | public |
| c | GET | `/public/page-handles/{handle}/` | `api_v1_public_page_handles_retrieve` | public |
| c | GET | `/public/profiles/{handle}/` | `api_v1_public_profiles_retrieve` | public |
| c | GET | `/public/profiles/{handle}/activity` | `api_v1_public_profiles_activity_retrieve` | public |
| c | GET | `/public/profiles/{handle}/events` | `api_v1_public_profiles_events_retrieve` | public |
| c | GET | `/public/profiles/{handle}/github` | `api_v1_public_profiles_github_retrieve` | public |
| c | GET | `/public/profiles/{handle}/projects` | `api_v1_public_profiles_projects_retrieve` | public |
| n | GET | `/space-displays/{token}/state/` | `api_v1_space_displays_state_by_path_token_retrieve` | display/station/provider |
| n | POST | `/space-displays/register/` | `api_v1_space_displays_register_create` | display/station/provider |
| n | GET | `/space-displays/state/` | `api_v1_space_displays_state_by_header_token_retrieve` | display/station/provider |
| c | GET | `/wallet/apple/v1/devices/{device}/registrations/{pass_type}` | `api_v1_wallet_apple_v1_devices_registrations_retrieve` | display/station/provider |
| c | POST | `/wallet/apple/v1/log` | `api_v1_wallet_apple_v1_log_create` | display/station/provider |
| c | GET | `/wallet/apple/v1/passes/{pass_type}/{serial}` | `api_v1_wallet_apple_v1_passes_retrieve` | display/station/provider |
| n | GET | `/wallet/guest-pass/{token}.pkpass` | `api_v1_wallet_guest_pass_.pkpass_retrieve` | display/station/provider |
