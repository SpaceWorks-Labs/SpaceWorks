# analytics

## Owns

Outside analytics tools: a read-only database login per space (and one for the platform) over versioned views,
Metabase and Grafana embedding, and the web telemetry settings.

Entry points for other apps: `telemetry_service`.

## Main models

`AnalyticsConnection`, `PlatformAnalyticsConnection`.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/admin/platform` | 10 | superadmin |
| `/api/v1/admin/makerspaces/{makerspace_id}/grafana` | 7 | staff action, per route: see the view |
| `/api/v1/admin/makerspaces/{makerspace_id}/metabase` | 5 | staff action, per route: see the view |
| `/api/v1/admin/platform/grafana/dashboards` | 2 | superadmin |
| `/api/v1/admin/makerspaces/{makerspace_id}/telemetry` | 1 | staff action, per route: see the view |
| `/api/v1/admin/platform/metabase/dashboards` | 1 | superadmin |

The full list, with request and response shapes, is the OpenAPI schema at `/schema/`. The actions are the ones the
view itself names; a service may check more. "Public" means no sign-in; such a route may still need a signed link, a
code or a key. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

None.

## Signals sent and received

Sends none of its own. Receives `pre_migrate`, `post_migrate`, `post_delete`.

## Settings, module and capability keys

- Module keys: `analytics`.
- Settings read: `GRAFANA_ALLOW_PRIVATE_HOSTS`. Meanings are in the [environment
reference](../../../docs/environment-reference.md).

## Constants

Its limits: `MAX_DASHBOARDS` (50), `CONNECT_SECONDS` (4), `EMBED_TTL_SECONDS` (600), `IMAGE_LIMIT` (8,388,608),
`JSON_LIMIT` (1,048,576), `READ_SECONDS` (8), `RENDER_READ_SECONDS` (30).

## Calls

`accounts`, `admin_api`, `audit`, `core`, `makerspaces`, `managed_hosting`, `tenant_migration`, `tenant_rls`.

## Called by

`makerspaces`, `managed_hosting`.

## When its module is off

With `analytics` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. The app cannot be left out of a
deployment (per-space analytics logins; off unless a space turns the module on).

## Tests

`backend/tests/analytics/`.

Run them with `./scripts/dev.sh test --area analytics`.
