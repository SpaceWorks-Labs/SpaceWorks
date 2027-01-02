# supervised-sessions

Sessions where one member supervises others on a machine.

## Screens

`SupervisedSessionsPage`, `SupervisedWorkspace`, `SupervisedMachineSelect`, `SupervisedMachineTab`,
`SupervisedSessionList`, `SupervisedSessionManager`, `SupervisedStartForm`, `SuperviseeAdd`, `SuperviseePeoplePicker`.

## Routes

- `/machines/:machineId/supervise`: `SupervisedSessionsPage`
- `/member/supervised-sessions`: `SupervisedSessionsPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`.

## Who can see it

Members allowed to supervise.
