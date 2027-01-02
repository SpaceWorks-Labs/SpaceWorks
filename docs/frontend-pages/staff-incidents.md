# Incidents

## Route(s)

- `/admin/incidents`
- `/m/:slug/admin/incidents`

**Audience** Staff. Space management or an action in `INCIDENT_READER_ACTIONS`, with `safety.incidents`. Record visibility is area-scoped. See the [console path rules](README.md#staff-console).

## What the page does

Filter the incident register, open records and record or update issues where authorized. Empty results, loading, failed reads and actions are visible.

## What changed for 1.0.0 and why

- Incident time validation was tightened so invalid incident timestamps are caught at entry. `9bb50d9c0`

## Backend it talks to

`/admin/makerspaces/:id/incidents`, incident detail, and saved views under `/admin/makerspaces/:id/saved-views`. Keys `incidentKeys.list` and `incidentKeys.detail`.

## Source

- [frontend/src/features/incidents/IncidentRegister.tsx](../../frontend/src/features/incidents/IncidentRegister.tsx)
