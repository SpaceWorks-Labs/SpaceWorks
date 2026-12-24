# accounts

## Owns

People, sign-in and authority. One global `User` per person, password, passkey, social, OIDC and phone sign-in,
two-step sign-in, device grants for the native apps, saved details, account merge and deletion, and the role-to-action
resolution every scoped query goes through.

Entry points for other apps: `rbac.can`, `rbac.scope_by_action`, `rbac.scope_by_makerspace`,
`staff_identity.require_staff_mfa`.

## Main models

`User`, `DeviceGrant`, `DeviceAttestationChallenge`, `NativeAppRegistration`, `DeviceRefreshFamily`,
`MemberClaimCode`, `SocialIdentity`, `AccountMergeIntent`, `AccountMergeRecord`, `AccountProfilePhoto`,
`AccountPurgeObject`, `AccountPurgeProgress`. The app has 50 models in all; these are the ones other tables refer to
most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/auth/social` | 11 | decided in the view, by space, record or role: see [views_github.py](views_github.py), [views_github_native.py](views_github_native.py), [views_oidc_browser.py](views_oidc_browser.py) and 3 more |
| `/api/v1/auth/reauth` | 10 | decided in the view, by space, record or role: see [views.py](passkeys/views.py), [views_reauthentication.py](views_reauthentication.py) |
| `/api/v1/auth/device` | 9 | decided in the view, by space, record or role: see [views_device.py](views_device.py), [views_device_event.py](views_device_event.py), [views_device_passkey.py](views_device_passkey.py) and 1 more |
| `/api/v1/auth/account-merge` | 7 | decided in the view, by space, record or role: see [views_account_merge.py](views_account_merge.py) |
| `/api/v1/auth/mfa` | 7 | decided in the view, by space, record or role: see [views.py](passkeys/views.py), [views_mfa.py](views_mfa.py) |
| `/api/v1/admin/platform` | 6 | superadmin |
| `/api/v1/auth/passkeys` | 6 | decided in the view, by space, record or role: see [views.py](passkeys/views.py) |
| `/api/v1/auth/account` | 5 | decided in the view, by space, record or role: see [views_account_deletion.py](views_account_deletion.py), [views_account_restore.py](views_account_restore.py) |
| `/api/v1/auth/phone` | 5 | decided in the view, by space, record or role: see [views_phone.py](views_phone.py) |
| `/api/v1/member/saved-details` | 5 | signed-in person |
| `/api/v1/admin/makerspaces/{makerspace_id}/staff-invitations` | 3 | decided in the view, by space, record or role: see [views_staff_invitations.py](views_staff_invitations.py) |
| `/api/v1/admin/platform/accounts` | 3 | superadmin |

84 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `drain_password_reset_envelopes_task` | every minute |
| `expire_pii_access_windows_task` | every 5 minutes |
| `flush_channel_usage_task` | every minute |
| `process_saved_details` | every 5 minutes |
| `purge_auth_challenges_task` | daily at 03:30 UTC |
| `purge_deleted_accounts_task` | daily at 03:20 UTC |
| `purge_login_security_task` | daily at 03:40 UTC |
| `recover_security_alerts_task` | every 5 minutes |

Started on demand by the app: `revoke_apple_tokens_task`, `deliver_security_alert_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends `mfa_changed` and `login_refused`. Receives `user_logged_in`, `pre_save` of `User`, `post_save` of `User`,
`user_login_failed`, `refused`, model save and delete signals of `IPAccessRule`, `login_refused`, `mfa_changed`,
`user_locked_out`, `post_save` of `MakerspaceMembership`, `post_save`, `post_delete`, `post_delete` of
`MakerspaceMembership`.

## Settings, module and capability keys

- Module keys: `member_accounts`, `mobile`.
- Switches under those modules: `mobile.push`, `mobile.watch_actions`.
- Settings read: `ACCOUNT_DELETION_RETENTION_DAYS`, `ACCOUNT_SAVED_ASSET_BUDGET_BYTES`,
`ACCOUNT_SAVED_DETAILS_ENABLED`, `ACCOUNT_SAVED_RESUME_SCANNER`, `ACCOUNT_SAVED_RESUME_SCAN_REQUIRED`,
`ADMIN_SITE_NAME`, `AUTH_COOKIE_PATH`, `AUTH_COOKIE_SAMESITE`, `AUTH_COOKIE_SECURE`, `AUTH_REFRESH_COOKIE`,
`AUTH_REFRESH_CSRF_HEADER`, `BEHIND_TRUSTED_PROXY`, `CORS_ALLOWED_ORIGINS`, `DEVICE_ANDROID_ATTESTATION_VERIFY_TOKEN`,
`DEVICE_ANDROID_ATTESTATION_VERIFY_URL`, `DEVICE_APPLE_ATTESTATION_VERIFY_TOKEN` and 48 more; also the shared `AWS_`
storage settings. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_EDGE` (1,024), `MAX_FAILED_ATTEMPTS` (100), `MAX_NEXT_LENGTH` (512), `MAX_PASSKEYS` (10),
`MAX_RESUME_BYTES` (10,485,760), `MAX_SPACES` (20), `MAX_UPSTREAM` (8), `BUCKET_TTL_SECONDS` (259,200),
`CACHE_SECONDS` (60), `COOKIE_MAX_AGE` (34,560,000).

## Calls

`admin_api`, `apiclients`, `audit`, `backup`, `bookings`, `card_designs`, `core`, `data_export`, `encryption`,
`events`, `evidence`, `forms_schema`, `hardware_requests`, `integrations`, `inventory`, `machines`, `maker_formats`,
`makerspaces`, `member_answers`, `operations`, `organizations`, `payments`, `presence`, `separability`,
`tenant_migration`, `tenant_rls`.

## Called by

`admin_api`, `analytics`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `data_export`,
`devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `groupings`, `hardware_requests`,
`hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`,
`managed_hosting`, `member_answers`, `notifications`, `operations`, `organizations`, `payments`, `payments_rail`,
`presence`, `procurement`, `separability`, `shop`, `space_controls`, `tenant_migration`, `warranty`.

## When its module is off

With `member_accounts`, `mobile` off for a space, the matching routes answer 404 with the code `module_disabled` and
the screens disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out
of a deployment (people, sign-in and RBAC: every request resolves through it).

## Tests

`backend/tests/accounts/`.

Run them with `./scripts/dev.sh test --area auth`.
