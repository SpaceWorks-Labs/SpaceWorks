# Supervised machine use

## Route(s)

- `/machines/:machineId/supervise`
- `/member/supervised-sessions`
- `/m/:slug/machines/:machineId/supervise`
- `/m/:slug/member/supervised-sessions`

**Audience** Signed-in participant. gate: see `SupervisedSessionsPage.tsx` and its API. Actions depend on the user’s assignment and machine or session state.

## What the page does

Open supervised-use actions for a machine or see your sessions. The page reports loading, an empty list and failures when an operation is refused or cannot finish.

## What changed for 1.0.0 and why

- Retry is reserved for recoverable failures so a refused supervised action is distinguishable from an outage. `a927dfaf2`

## Backend it talks to

GET `/member/makerspaces/:id/supervised-sessions` and `/member/supervised-sessions/:id`, plus POST `/member/machines/:id/supervised-sessions` and session actions. Keys `supervisedKeys.list` and `supervisedKeys.detail`.

## Source

- [frontend/src/features/supervised-sessions/SupervisedSessionsPage.tsx](../../frontend/src/features/supervised-sessions/SupervisedSessionsPage.tsx)
