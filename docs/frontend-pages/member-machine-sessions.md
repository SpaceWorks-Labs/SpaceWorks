# Start machine use and view your sessions

## Route(s)

- `/machines/:machineId/use`
- `/m/:slug/machines/:machineId/use`
- `/member/machine-sessions`
- `/m/:slug/member/machine-sessions`

**Audience** Signed-in machine user. Machine session admission comes from the preview and session endpoints. Gate details are in `UseMachinePage.tsx` and the machine session client.

## What the page does

Preview eligibility, start an available session and see its live timer. View past sessions and their outcomes in My sessions. Loading, refusal, empty history and action errors have separate feedback.

## What changed for 1.0.0 and why

- Machine use gained a start sheet, live timer and owner history so members can see and manage their usage (L23). `40f68be7a`

## Backend it talks to

GET `/member/machines/:id/session` and `/member/machine-sessions`. POST `/member/machines/:id/sessions/start` and `/member/machine-sessions/:id/stop`. Query keys are in `sessionKeys`.

## Source

- [frontend/src/features/machine-sessions/UseMachinePage.tsx](../../frontend/src/features/machine-sessions/UseMachinePage.tsx)
- [frontend/src/features/machine-sessions/MySessionsPage.tsx](../../frontend/src/features/machine-sessions/MySessionsPage.tsx)
