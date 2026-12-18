"""R8 lane A shard 02: event-addressed programme routes (apps/events), rows read from the real authority code.

Every row below resolves its event (or series) through `event_authority.get_event(actor, pk, permission)` (a direct call). `get_event` ends
in `require` -> `can`, and `can` for EVERY permission string (including None and VIEW) starts with `can_manage_grants`, whose
first question is `rbac.can(actor, MANAGE_EVENTS, event.makerspace_id)`; a non-manager then needs a resource or organiser
grant, which the census fixture world does not have. That is the same `grant manage_events` clause the derived
`contributions.views_admin` rows carry. The uniform 403 for an event-addressed staff route (decision 506) is the transport
layer's, not the handler's. Only methods the class itself defines (or inherits from a command base) are listed; a verb the
class does not define is not live and would be a stale key.
Series: `SeriesGuestsView.get` = `get_event(..., VIEW, series=True)`; `EventSeriesDetailView.patch` asks
`can_manage_grants(series)` first (the manager branch), every later `require` is a finer grant check.
"""
_E = (("grant", ("manage_events",)),)

ROWS = (
    ("apps.events.certificates.print_preview", "BadgePreviewView", "POST", _E),
    ("apps.events.programme.series_guests", "SeriesGuestsView", "GET", _E),
    ("apps.events.views_series", "EventSeriesDetailView", "PATCH", _E),
)
