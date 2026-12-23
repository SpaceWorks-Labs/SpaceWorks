# machine-sessions

Starting and ending timed use of a machine, and a member's own sessions.

## Screens

`MySessionsPage`, `UseMachinePage`, `SessionTimerCard`.

## Routes

- `/machines/:machineId/use`: `UseMachinePage`
- `/member/machine-sessions`: `MySessionsPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `staffRequest`.

## Who can see it

Signed-in members who may use the machine.
