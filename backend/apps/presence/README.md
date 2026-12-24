# presence

## Owns

Who is in the space now: check-in and check-out sessions, the check a facility request must pass, preferences about
being shown, and display screens including Anthias players.

Entry points for other apps: `guard.require_active_member_presence`, `services.start_session`, `services.end_session`.

## Main models

`AnthiasPlayer`, `DisplayScreen`, `AnthiasAssetLink`, `PresencePreference`, `PresenceSession`, `PresenceSettings`,
`SpaceNowConfig`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/makerspace/{makerspace_id}/presence-sessions` | 7 | decided in the view, by space, record or role: see [views_screen_privacy.py](views_screen_privacy.py), [views_staff.py](views_staff.py), [views_staff_guests.py](views_staff_guests.py) and 1 more |
| `/api/v1/public/{makerspace_slug}/presence-sessions` | 6 | decided in the view, by space, record or role: see [views.py](views.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/presence-displays` | 5 | decided in the view, by space, record or role: see [views_anthias.py](views_anthias.py), [views_display_admin.py](views_display_admin.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/anthias-players` | 4 | decided in the view, by space, record or role: see [views_anthias.py](views_anthias.py) |
| `/api/v1/public/makerspaces/{makerspace_slug}/presence` | 3 | decided in the view, by space, record or role: see [views_display.py](views_display.py), [views_now_config.py](views_now_config.py), [views_public.py](views_public.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/presence-now-config` | 1 | decided in the view, by space, record or role: see [views_now_config.py](views_now_config.py) |
| `/api/v1/public/makerspaces/{makerspace_slug}/machines` | 1 | public |
| `/api/v1/space-displays` | 1 | public |
| `/api/v1/space-displays/register` | 1 | public |
| `/api/v1/space-displays/state` | 1 | public |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. A permission is named only when
every route in the row always asks for it; for the rest, the linked view decides. "Public" means no sign-in; such a
route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `expire_presence_sessions_task` | 60.0 |

Started on demand by the app: `sync_anthias_player_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `pre_delete` of `MemberProject`, `pre_delete` of `AccountProject`, model save and
delete signals.

## Settings, module and capability keys

- Module keys: `presence`.
- Switches under those modules: `presence.public_display`, `display.anthias_push`.
- Settings read: `ANTHIAS_ALLOW_PRIVATE_HOSTS`, `OUTBOUND_BLOCKED_NETWORKS`, `PUBLIC_APP_BASE_URL`. Meanings are in
the [environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_CARDS` (24), `MAX_EVENTS` (200), `MAX_HIGHLIGHTS` (8), `MAX_MACHINES` (60), `MAX_PLAYERS`
(10), `MAX_RESULTS` (20), `MAX_SKILLS` (4), `MAX_SPONSORS` (24), `MAX_UNCLAIMED` (2,000), `MAX_UNCLAIMED_PER_BLOCK`
(40).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `bookings`, `core`, `events`, `hardware_requests`, `integrations`,
`inventory`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`, `operations`, `payments`, `separability`,
`tenant_migration`.

## Called by

`accounts`, `admin_api`, `bookings`, `data_export`, `devices`, `event_reimbursements`, `events`, `hardware_requests`,
`inventory`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`, `operations`, `tenant_migration`.

## When its module is off

With `presence` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. A deployment can leave the app out
completely by naming `presence` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables,
migrations and purge plans stay.

## Tests

`backend/tests/presence/`.

Run them with `./scripts/dev.sh test --area presence`.
