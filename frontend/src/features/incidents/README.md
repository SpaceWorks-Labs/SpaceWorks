# incidents

The safety incident register: recording, triage and follow-ups, plus a member's own reports.

## Screens

`IncidentRegister`, `IncidentDetail`, `IncidentFields`, `IncidentFollowUps`, `IncidentTriage`,
`MemberIncidentReports`, `RecordIncidentDialog`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `staffRequest`.
- `queryKey` roots: `incidents`, `machine_id`.
- Invalidates: `incidents`.

## Who can see it

Staff tab `incidents` when `safety.incidents` is on; members see their own reports.
