# platformOverview

The platform overview: totals across spaces, modules and money.

## Screens

`PlatformOverviewPage`, `OverviewBlockSection`, `OverviewModulesSection`, `OverviewMoneySection`,
`PlatformOverviewControls`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `platformOverviewApi.ts`.
- Shared helpers: `getAccessToken`, `staffRequest`, `staffRequestBlob`.
- `queryKey` roots: `platform-overview`.
- Invalidates: `platform-overview`.

## Who can see it

The superadmin.
