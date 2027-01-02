# id_programmes

## Owns

ID card programmes run by an organization: who may join, applications, imports and the cards issued. Rendering belongs
to `card_designs`.

Entry points for other apps: the join and card services.

## Main models

`IdProgramme`, `IdProgrammeCard`, `IdProgrammeImport`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/public/organizations/{slug}/id-programmes` | 5 | decided in the view, by space, record or role: see [views_public.py](views_public.py) |
| `/api/v1/admin/id-programmes/{pk}/card-jobs` | 2 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py), [views_preview.py](views_preview.py) |
| `/api/v1/admin/id-programmes/{pk}/cards` | 2 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py) |
| `/api/v1/admin/id-programmes/{pk}/imports` | 2 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py) |
| `/api/v1/admin/id-programme-cards/{pk}` | 1 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py) |
| `/api/v1/admin/id-programme-cards/{pk}/download` | 1 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py) |
| `/api/v1/admin/id-programme-cards/{pk}/email` | 1 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py) |
| `/api/v1/admin/id-programme-cards/{pk}/photo-request` | 1 | decided in the view, by space, record or role: see [views_cards.py](views_cards.py) |
| `/api/v1/admin/id-programmes/{pk}` | 1 | decided in the view, by space, record or role: see [views.py](views.py) |
| `/api/v1/admin/id-programmes/{pk}/approval` | 1 | decided in the view, by space, record or role: see [views.py](views.py) |
| `/api/v1/admin/id-programmes/{pk}/archive` | 1 | decided in the view, by space, record or role: see [views_archive.py](views_archive.py) |
| `/api/v1/admin/id-programmes/{pk}/design` | 1 | decided in the view, by space, record or role: see [views.py](views.py) |

3 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives none.

## Settings, module and capability keys

- Module keys: none of its own.
- Settings read: `PUBLIC_APP_BASE_URL`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_DECISION` (500), `MAX_QUESTIONS` (12), `MAX_VALUE` (500).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `card_designs`, `core`, `encryption`, `evidence`, `forms_schema`,
`hardware_requests`, `integrations`, `inventory`, `makerspaces`, `organizations`, `separability`, `tenant_migration`.

## Called by

`card_designs`, `makerspaces`.

## When its module is off

A deployment can leave the app out completely by naming `id_programmes` in `TOMBSTONED_APPS`: routes, admin pages and
schema entries go, while tables, migrations and purge plans stay.

## Tests

`backend/tests/id_programmes/`.

Run them with `./scripts/dev.sh test --area membership`.
