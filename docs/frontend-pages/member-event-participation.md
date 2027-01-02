# Attendance reply, crew sign-up and application reviews

## Route(s)

- `/member/events/:eventId/attendance`
- `/m/:slug/member/events/:eventId/attendance`
- `/member/events/:eventId/crew`
- `/m/:slug/member/events/:eventId/crew`
- `/member/application-reviews`
- `/m/:slug/member/application-reviews`

**Audience** Signed-in participant / assigned reviewer. Attendance and crew use event-scoped owner access. Review work is scoped to the review stages assigned to the person.

## What the page does

Reply about attendance, sign up for an offered crew role or review queued applications when assigned. The screens show current status, loading, empty lists or refusals.

## What changed for 1.0.0 and why

- Review stages, attendance replies and crew sign-up were added as separate participant tasks (L21a). `d3ba51adc`
- Crew sign-up can prefill dietary needs on request so the member controls reuse of saved information (#28). `a32f972f4`

## Backend it talks to

Attendance and crew use `/member/events/:eventId/attendance/` and `/member/events/:eventId/crew-signup/`. Review reads use `/admin/my-application-reviews/` and `/admin/events/:id/application-stages/:stageId/my-reviews/`. Keys `['member-attendance', eventId]`, `['member-crew', eventId]` and `['my-review-stages']`.

## Source

- [frontend/src/features/events/participation/AttendanceReplyPage.tsx](../../frontend/src/features/events/participation/AttendanceReplyPage.tsx)
- [frontend/src/features/events/participation/CrewSignupPage.tsx](../../frontend/src/features/events/participation/CrewSignupPage.tsx)
- [frontend/src/features/events/participation/ApplicationReviewsPage.tsx](../../frontend/src/features/events/participation/ApplicationReviewsPage.tsx)
