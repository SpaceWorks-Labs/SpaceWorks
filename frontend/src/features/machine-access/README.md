# machine-access

Who may use a machine: grants, required quizzes, open-to-all, and a member's own access.

## Screens

`MachineAccessPanel`, `MachineAccessScreen`, `MachineAccessGrantForm`, `MachineRequiredQuiz`, `MemberMachineAccess`,
`MemberMachineAccessSection`, `OpenToAllToggle`, `RegisterMachineAccessBar`, `RevokeAccessDialog`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `staffRequest`, `memberRequest`.
- `queryKey` roots: `machine-access`.

## Who can see it

Staff who manage machines; members see their own access.
