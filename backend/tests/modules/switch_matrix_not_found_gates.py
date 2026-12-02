"""Routes whose module gate is a bare, dedicated `not_found` 404 (owner decision 984b, 2026-11-20).

Presence check-in/displays, shelf checks and the device-adapter surfaces answer a plain 404 when their module is off,
by design: the same 404 as a missing object, so nothing about the space's configuration leaks (`presence/policy.py
require_enabled`, `devices/services_shelf_pointer.authorize`). The crawler used to refuse `not_found` as a gate (it is
also the missing-object answer), which left these routes ungated in the snapshot and flaky in the pairwise sample.

This frozen, reviewed list is the ONLY place `not_found` counts as an off answer: `compute_route_map` accepts a
`not_found` cold response as a gate for exactly these routes, and `validate_snapshot` accepts it for exactly these
routes. Every one also has a frozen on-response row in `test_switch_matrix_on_responses`. Never grow this list from a
crawl; a new entry needs the same source review.
"""

NOT_FOUND_GATED = frozenset({
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/adapter-credentials',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/adapters',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/anthias-players',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/presence-displays',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/presence-now-config',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/presence-sessions/check-in-guests',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/presence-sessions/current',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/presence-sessions/privacy',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/shelf-checks',
    'GET /api/v1/admin/makerspace/<int:makerspace_id>/shelf-pointer/locations',
    'GET /api/v1/admin/makerspaces/<int:makerspace_id>/image-adapter',
    'GET /api/v1/admin/makerspaces/<int:makerspace_id>/machine-sessions',
    'GET /api/v1/public/<slug:makerspace_slug>/events-calendar.ics',
    'GET /api/v1/public/<slug:makerspace_slug>/presence-sessions/current',
    'GET /api/v1/public/<slug:makerspace_slug>/presence-sessions/preferences',
    'GET /api/v1/public/<slug:makerspace_slug>/presence-sessions/projects',
    'GET /api/v1/public/makerspaces/<slug:makerspace_slug>/machines/now/',
    'GET /api/v1/public/makerspaces/<slug:makerspace_slug>/presence/here-now/',
    'GET /api/v1/public/makerspaces/<slug:makerspace_slug>/presence/now/',
    'POST /api/v1/admin/makerspace/<int:makerspace_id>/anthias-players',
    'POST /api/v1/admin/makerspace/<int:makerspace_id>/presence-displays',
    'POST /api/v1/admin/makerspace/<int:makerspace_id>/presence-displays/link',
    'POST /api/v1/admin/makerspace/<int:makerspace_id>/presence-sessions/check-in',
    'POST /api/v1/admin/makerspace/<int:makerspace_id>/presence-sessions/check-out',
    'POST /api/v1/admin/makerspace/<int:makerspace_id>/shelf-pointer/clear',
    'POST /api/v1/admin/makerspaces/<int:makerspace_id>/image-adapter/test',
    'POST /api/v1/admin/makerspaces/<int:makerspace_id>/machine-sessions',
    'POST /api/v1/public/<slug:makerspace_slug>/presence-sessions',
    'POST /api/v1/public/<slug:makerspace_slug>/presence-sessions/current/end',
    'POST /api/v1/public/<slug:makerspace_slug>/presence-sessions/current/renew',
})
