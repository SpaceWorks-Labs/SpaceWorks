# accountSavedDetails

Details a person saves once and reuses in forms: answers, a resume vault, export and pre-filling a registration.

## Screens

`SavedDetailsPage`, `ResumeVault`, `SavedDetailEditor`, `SavedDetailsExport`.

## Routes

None of its own; other screens render its components.

## API and query keys

- API modules: `api.ts`.
- Shared helpers: `memberRequest`, `memberRequestBlob`.
- `queryKey` roots: `member`.

## Who can see it

The signed-in person, for their own details.
