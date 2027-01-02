# Event stage forms and responses

## Route(s)

- `/member/events/:eventId/stage-forms`
- `/m/:slug/member/events/:eventId/stage-forms`
- `/member/events/:eventId/stage-forms/:stageFormId`
- `/m/:slug/member/events/:eventId/stage-forms/:stageFormId`
- `/member/events/:eventId/stage-responses/:responseId`
- `/m/:slug/member/events/:eventId/stage-responses/:responseId`

**Audience** Signed-in event participant. `MemberEventAddonRoutes` resolves the space and event ID before `ProgrammeAccess`. Form and response admission comes from the server.

## What the page does

List assigned stage forms and open or submit a response. A form can offer saved-details prefill. Loading, no forms or unavailable response and action errors have different states.

## What changed for 1.0.0 and why

- Stage forms and responses gained direct links so participants can open them from notices. `c55ff9060`
- Form-specific save status and conflict handling protect staged form edits. `32930c35f`

## Backend it talks to

GET `/member/makerspaces/:id/events/:eventId/stage-forms/` and `/member/makerspaces/:id/events/:eventId/stage-responses/:responseId/`. The response handles stage uploads and commands. Keys start with `stageKey(scope)`. Prefill uses `/member/saved-details/` and `savedDetailsKey(actorId)`.

## Source

- [frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx](../../frontend/src/features/events/eventAddons/MemberEventAddonRoutes.tsx)
- [frontend/src/features/events/stagedForms/StageForms.tsx](../../frontend/src/features/events/stagedForms/StageForms.tsx)
- [frontend/src/features/events/stagedForms/StageForm.tsx](../../frontend/src/features/events/stagedForms/StageForm.tsx)
- [frontend/src/features/events/stagedForms/api.ts](../../frontend/src/features/events/stagedForms/api.ts)
