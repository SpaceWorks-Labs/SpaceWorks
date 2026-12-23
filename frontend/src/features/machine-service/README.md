# machine-service

The public status page for one job, and shared queue and cancel controls.

## Screens

`PublicMachineServiceStatusPage`, `MemberServiceRequestRows`, `OwnerCancel`, `QueueSummary`, `ServiceCancelButton`,
`ServiceRequestEta`.

## Routes

- `/machine-service/requests/:publicToken`: `PublicMachineServiceStatusPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `publicV1Request`, `getAccessToken`.

## Who can see it

Whoever holds the job's link; the owner can cancel.
