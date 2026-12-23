# machine-jobs

Requesting a machine job (3D printing included), its quote, files and progress, and a member's own jobs.

## Screens

Main components: `JobRequestPage`, `MachineJobPage`, `MyMachineJobsPage`, `JobChangesPanel`, `JobConfirmStep`,
`JobConsumablesReportCard`, `JobDetailsStep`, `JobFilesStep`, `JobPickupCard`, `JobQueueStatus`, `JobQuoteCard`,
`JobTimeline`, `JobTypeStep`, `MemberJobMedia`. 3 smaller components sit beside them.

## Routes

- `/machine-jobs/new`: `JobRequestPage`
- `/member/machine-jobs`: `MyMachineJobsPage`
- `/member/machine-jobs/:jobId`: `MachineJobPage`
- `/print`: `PublicPrintRequestPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `tenantPublicRequest`, `logout`, `getAccessToken`, `refreshAccessToken`.
- `queryKey` roots: `member`, `public-printer-consumable-pools`, `machine-intake`.
- Invalidates: `member`, `public-printer-consumable-pools`.

## Who can see it

Follows the `machine_service` module. The job pages need the person who asked.
