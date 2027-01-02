# card_designs

## Owns

The shared card engine: designs and their revisions, fonts and photos, PDF and image rendering, print jobs, the public
card check, wallet passes and staff cards. Member, event and programme cards all use it.

Entry points for other apps: the design, rendering and job services.

## Main models

`CardDesign`, `CardPhotoBatch`, `WalletPass`, `CardApprovalSetting`, `CardBrandKit`, `CardDesignApproval`,
`CardDesignAsset`, `CardDesignRevision`, `CardFont`, `CardHolderExtras`, `CardJob`, `CardNumberCounter`. The app has
27 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/member/cards` | 13 | decided in the view, by space, record or role: see [views_cutout.py](views_cutout.py), [views_holder.py](views_holder.py), [views_holder_face.py](views_holder_face.py) and 1 more |
| `/api/v1/admin/makerspaces/{makerspace_id}/card-photo-batches` | 5 | decided in the view, by space, record or role: see [views_photo_batch.py](views_photo_batch.py) |
| `/api/v1/admin/card-designs/{pk}/assets` | 3 | decided in the view, by space, record or role: see [views_assets.py](views_assets.py) |
| `/api/v1/admin/card-designs/{pk}/fonts` | 3 | decided in the view, by space, record or role: see [views_assets.py](views_assets.py) |
| `/api/v1/admin/card-designs/{pk}/revisions` | 3 | decided in the view, by space, record or role: see [views_history.py](views_history.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/card-templates` | 3 | decided in the view, by space, record or role: see [views_templates.py](views_templates.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/staff-cards` | 3 | decided in the view, by space, record or role: see [views_staff_card_output.py](views_staff_card_output.py), [views_staff_cards.py](views_staff_cards.py) |
| `/api/v1/admin/platform` | 3 | superadmin |
| `/api/v1/admin/card-designs/{pk}/asset-library` | 2 | decided in the view, by space, record or role: see [views_library.py](views_library.py) |
| `/api/v1/admin/card-designs/{pk}/holders` | 2 | decided in the view, by space, record or role: see [views_history.py](views_history.py) |
| `/api/v1/admin/events/{pk}/badge-designs` | 2 | decided in the view, by space, record or role: see [views_badges.py](views_badges.py) |
| `/api/v1/admin/makerspaces/{makerspace_id}/card-designs` | 2 | decided in the view, by space, record or role: see [views_designs.py](views_designs.py), [views_title_cards.py](views_title_cards.py) |

62 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `purge_expired_card_job_results` | hourly at minute 7 |
| `refresh_wallet_passes` | every 30 minutes |
| `remind_photo_requests` | hourly at minute 17 |
| `resume_card_jobs` | every minute |

Started on demand by the app: `process_card_job`, `process_photo_cutout`, `process_photo_batch`,
`fetch_card_font_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `post_delete` of `CardPhotoCutout`, `post_delete` of `CardPhotoBatchItem`.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `CARD_FONT_CACHE_DIR`, `CARD_FONT_DOWNLOADS_ENABLED`, `CARD_FONT_SOURCE_URL`,
`CARD_HOLDER_PHOTO_PRESIGN_THROTTLE_ENABLED`, `CARD_PHOTO_MODEL_PATH`, `CELERY_TASK_ALWAYS_EAGER`,
`EVIDENCE_URL_TTL_SECONDS`, `PUBLIC_API_BASE_URL`, `PUBLIC_APP_BASE_URL`, `PUBLIC_IMAGE_BUCKET`,
`WALLET_APPLE_PASS_TYPE_ID`, `WALLET_APPLE_TEAM_ID`, `WALLET_GOOGLE_ISSUER_ID`; also the shared `AWS_` storage
settings. Meanings are in the [environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_ALT` (120), `MAX_ASSETS` (12), `MAX_BLEED_MM` (5.0), `MAX_CARDS` (50), `MAX_CARDS_PER_PDF`
(1,000), `MAX_CATALOGUE_BYTES` (1,048,576), `MAX_CHARS` (200), `MAX_COLOURS` (6), `MAX_COLUMNS` (40),
`MAX_COUNTER_VALUE` (2,147,483,647).

## Calls

`accounts`, `admin_api`, `audit`, `boxes`, `core`, `encryption`, `events`, `evidence`, `hardware_requests`,
`id_programmes`, `integrations`, `inventory`, `machines`, `makerspaces`, `managed_hosting`, `operations`,
`organizations`, `separability`, `space_controls`, `tenant_migration`, `tenant_rls`.

## Called by

`accounts`, `admin_api`, `events`, `id_programmes`, `makerspaces`, `managed_hosting`, `operations`,
`tenant_migration`.

## When its module is off

The app cannot be left out of a deployment (the shared card engine used by member, event and programme cards).

## Tests

`backend/tests/card_designs/`.

Run them with `./scripts/dev.sh test --area membership`.
