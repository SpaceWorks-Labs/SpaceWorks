# printing

The older 3D print request form and its parts.

## Screens

`PublicPrintRequestPage`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `publicApi.ts`.
- Shared helpers: `tenantPublicRequest`, `publicV1Request`.
- `queryKey` roots: `public-printer-consumable-pools`, `print-materials`, `public-printer-queues`,
`public-printer-status`.
- Invalidates: `public-printer-consumable-pools`.

## Who can see it

Reached through the job form: `/print` is an alias handled by `machine-jobs`.
