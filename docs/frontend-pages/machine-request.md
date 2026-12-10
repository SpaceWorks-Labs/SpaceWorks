# Request machine work and track a public job

## Route(s)

- `/machine-jobs/new`
- `/m/:slug/machine-jobs/new`
- `/print`
- `/m/:slug/print`
- `/machine-service/requests/:publicToken`
- `/m/:slug/machine-service/requests/:publicToken`

**Audience** Anonymous entry / eligible job requester. The form resolves tenant and job-type availability. Public tracking uses the job token. Owner controls use the person session.

## What the page does

Choose a service and complete its intake, including file upload where requested. Old print links open the common form or tracking screen. Tracking shows job status and an estimate when available. Owners may get a cancellation action. Empty service choices, missing links and failed submissions have their own states.

## What changed for 1.0.0 and why

- The common Request a job flow was added so machine types use one intake and queue (L12a, #140). `cea95624e`
- Status pages gained a per-job ETA with a fallback so requesters get a queue estimate when the data supports one. `8aaf29261`

## Backend it talks to

GET `/public/:slug/machine-types/:id/intake`, GET `/public/:slug/machine-jobs/types`, POST `/public/:slug/machine-jobs/uploads` and `/public/:slug/machine-jobs`, GET `/public/machine-service/requests/:token/status` and owner controls under `/member/machine-service/requests`. Queries use `jobKeys.types`, `serviceKeys.status` and `serviceKeys.owner`.

## Source

- [frontend/src/features/machine-jobs/JobRequestPage.tsx](../../frontend/src/features/machine-jobs/JobRequestPage.tsx)
- [frontend/src/features/machine-jobs/PrintRequestAlias.tsx](../../frontend/src/features/machine-jobs/PrintRequestAlias.tsx)
- [frontend/src/features/machine-service/PublicMachineServiceStatusPage.tsx](../../frontend/src/features/machine-service/PublicMachineServiceStatusPage.tsx)
