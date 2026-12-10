# Saved details vault

## Route(s)

- `/member/account/saved-details`
- `/m/:slug/member/account/saved-details`

**Audience** Signed-in person. `ProgrammeAccess` checks the person session. The page blocks after a denied vault read.

## What the page does

Review and manage details that can prefill future forms. The page offers export and shows pending or refused operations and load errors.

## What changed for 1.0.0 and why

- Saved details and autofill were added so repeat applicants can reuse their information. `cf909a695`
- Staged forms gained per-form save intent and conflict handling so one submission does not silently resolve another form’s edits. `32930c35f`
- Audited downloads were added to the saved-details workflow (FP2-D). `15b32e2c2`

## Backend it talks to

`/member/saved-details/` and its prefill, export and status endpoints. Keys begin with `savedDetailsKey(actorId)`.

## Source

- [frontend/src/features/accountSavedDetails/SavedDetailsPage.tsx](../../frontend/src/features/accountSavedDetails/SavedDetailsPage.tsx)
- [frontend/src/features/events/programme/ProgrammeRoutes.tsx](../../frontend/src/features/events/programme/ProgrammeRoutes.tsx)
- [frontend/src/features/events/programme/ProgrammeAccess.tsx](../../frontend/src/features/events/programme/ProgrammeAccess.tsx)
