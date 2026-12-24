# makerspaces

## Owns

The tenant root. `Makerspace` and its settings, the module registry and feature switches, limits, roles and
memberships, plans, waivers, member and account profiles, public pages, domains and the archive and purge life cycle.

Entry points for other apps: `platform.module_enabled`, `guards.require_module`, `guards.require_module_locked`,
`guards.require_feature`, `settings_authority.assert_setting_write`, `local_time.to_local`.

## Main models

`Makerspace`, `MakerspaceMembership`, `MembershipPlan`, `MemberProfile`, `MemberUnit`, `MakerspaceWaiver`,
`MembershipRequest`, `MakerspaceRole`, `Station`, `AccountProfile`, `AccountProject`, `MembershipTerm`. The app has 78
models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/member/makerspaces/{makerspace_id}/admission` | 10 | decided in the view, by space, record or role: see [views_admission.py](views_admission.py), [views_admission_changes.py](views_admission_changes.py), [views_admission_form.py](views_admission_form.py) and 1 more |
| `/api/v1/admin/makerspaces/{pk}/public-page` | 9 | decided in the view, by space, record or role: see [public_page_asset_views.py](public_page_asset_views.py), [public_page_editor_views.py](public_page_editor_views.py) |
| `/api/v1/admin/organizations/{pk}/public-page` | 9 | decided in the view, by space, record or role: see [public_page_asset_views.py](public_page_asset_views.py), [public_page_editor_views.py](public_page_editor_views.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/profile` | 8 | signed-in person |
| `/api/v1/member/profile` | 6 | signed-in person |
| `/api/v1/admin/makerspaces/{makerspace_id}/lost-found` | 5 | decided in the view, by space, record or role: see [lost_found_views.py](lost_found_views.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/account` | 5 | decided in the view, by space, record or role: see [views_renewal_self_service.py](views_renewal_self_service.py), [views_self_service.py](views_self_service.py) |
| `/api/v1/public/profiles` | 5 | decided in the view, by space, record or role: see [profile_github_views.py](profile_github_views.py), [public_profile_views.py](public_profile_views.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/member-cards` | 4 | decided in the view, by space, record or role: see [member_card_admin_views.py](member_card_admin_views.py), [member_card_admin_views_l3.py](member_card_admin_views_l3.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/showcase` | 4 | decided in the view, by space, record or role: see [showcase_views_space.py](showcase_views_space.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/guest-passes` | 4 | decided in the view, by space, record or role: see [views_guest_invitations.py](views_guest_invitations.py), [views_guest_passes.py](views_guest_passes.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/member-card` | 4 | decided in the view, by space, record or role: see [member_card_photo_review_views.py](member_card_photo_review_views.py), [member_card_views.py](member_card_views.py) |

104 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `cleanup_public_page_assets_task` | hourly at minute 10 |
| `purge_expired_operator_leases_task` | daily at 03:25 UTC |
| `refresh_github_contributions_task` | daily at 04:15 UTC |
| `run_membership_renewals_task` | hourly at minute 30 |

Started on demand by the app: `verify_github_ownership_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `pre_migrate`, `post_save` of `Makerspace`, `post_delete` of `Makerspace`, `post_save`
of `SocialIdentity`, `post_delete` of `SocialIdentity`, model save and delete signals, `pre_save` of `Makerspace`,
`pre_save` of `MakerspaceSecurityPolicy`.

## Settings, module and capability keys

- Module keys: `membership`.
- Switches under those modules: `membership.auto_renew`, `membership.lifecycle_mail`, `membership.self_service`,
`membership.self_export`, `membership.vouching`, `membership.application_form`, `payments.membership`,
`charges.membership`, `membership.broadcasts`, `membership.plan_rules`, `membership.public_plans`,
`membership.renewal_desk` and 46 more in the capability definitions of `makerspaces`.
- Settings read: `APPLICATION_FILE_RETENTION_DAYS`, `AUTH_COOKIE_SAMESITE`, `AUTH_COOKIE_SECURE`,
`CORS_ALLOWED_ORIGINS`, `DOMAIN_CHANGE_COOLDOWN_SECONDS`, `EVENT_ASSET_CLAMAV_HOST`, `EVENT_ASSET_CLAMAV_PORT`,
`EVENT_ASSET_SCAN_BACKEND`, `EVENT_STATION_PIN_PEPPER`, `EVIDENCE_ALLOWED_MIME`, `EVIDENCE_MAX_BYTES`,
`EVIDENCE_URL_TTL_SECONDS`, `GITHUB_API_TOKEN`, `HUB_LANDING_ENABLED`, `INFRA_HOSTS`,
`KIOSK_OPERATOR_LEASE_RETENTION_SECONDS` and 18 more; also the shared `AWS_` storage settings. Meanings are in the
[environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_ACHIEVEMENTS` (30), `MAX_ASSETS` (50), `MAX_BIO` (2,000), `MAX_BULK` (100), `MAX_CHUNK_BYTES`
(1,048,576), `MAX_CONDITIONS` (12), `MAX_CREDITS_PER_CALL` (100), `MAX_DOCUMENT_BYTES` (131,072), `MAX_EDGE` (2,048),
`MAX_EDUCATION` (10).

## Calls

`accounts`, `admin_api`, `analytics`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`,
`data_export`, `devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `forms_schema`,
`groupings`, `hardware_requests`, `hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`,
`maintenance`, `maker_formats`, `managed_hosting`, `member_answers`, `notifications`, `operations`, `organizations`,
`payments`, `presence`, `procurement`, `separability`, `shop`, `space_controls`, `storage_capabilities`,
`tenant_migration`, `tenant_rls`, `warranty`.

## Called by

`accounts`, `admin_api`, `analytics`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`,
`data_export`, `devices`, `encryption`, `event_reimbursements`, `events`, `evidence`, `forms_quiz`, `groupings`,
`hardware_requests`, `hosting_requests`, `id_programmes`, `integrations`, `inventory`, `machines`, `maintenance`,
`managed_hosting`, `member_answers`, `notifications`, `operations`, `organizations`, `payments`, `payments_rail`,
`presence`, `procurement`, `separability`, `shop`, `space_controls`, `tenant_migration`, `tenant_rls`, `warranty`.

## When its module is off

With `membership` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out of a
deployment (the tenant root, its module registry and settings authority).

## Tests

`backend/tests/makerspaces/`.

Run them with `./scripts/dev.sh test --area tenancy`.
