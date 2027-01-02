# stats

The public statistics page, its TV version and the staff settings for what is shown.

## Screens

`PublicStatsPage`, `PublicStatsTvPage`, `PublicStatsSettingsPanel`, `DomainPublicStats`,
`PublicStatsVisibilityControls`, `SectionOrderList`, `StatsBody`.

## Routes

- `/stats`: `PublicStatsPage`
- `/stats/tv`: `PublicStatsTvPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`, `settings/api.ts`.
- Shared helpers: `apiGet`, `staffRequest`.
- `queryKey` roots: `public-stats`, `public-stats-settings`.

## Who can see it

Public when the space shares statistics; settings are for staff.
