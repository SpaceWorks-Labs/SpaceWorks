# My machine jobs and job detail

## Route(s)

- `/member/machine-jobs`
- `/m/:slug/member/machine-jobs`
- `/member/machine-jobs/:jobId`
- `/m/:slug/member/machine-jobs/:jobId`

**Audience** Signed-in job owner. The machine job pages resolve the person and makerspace context. Job details and mutations check owner access.

## What the page does

Read your queue and individual job status. Respond to a quote, resubmit files or take other actions when offered. The screens show loading, no jobs, unavailable detail and mutation errors.

## What changed for 1.0.0 and why

- Member pages now pair with the common job request flow so requesters can follow and respond to jobs (L12a). `cea95624e`
- Machine screens gained explicit request states so a failed or unavailable job does not appear empty. `9bb50d9c0`

## Backend it talks to

GET `/member/machine-jobs` and `/member/machine-jobs/:id`. POST actions include `approve-quote`, `decline-quote`, `consumables` and `resubmit`. Keys `jobKeys.mine` and `jobKeys.detail`.

## Source

- [frontend/src/features/machine-jobs/MyMachineJobsPage.tsx](../../frontend/src/features/machine-jobs/MyMachineJobsPage.tsx)
- [frontend/src/features/machine-jobs/MachineJobPage.tsx](../../frontend/src/features/machine-jobs/MachineJobPage.tsx)
