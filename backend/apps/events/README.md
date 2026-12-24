# events

## Owns

Events and hackathons: registration, tickets, capacity and waitlists, staff roles, teams and applications, submissions
and judging, mentoring, shifts, badges and certificates, event pages and check-in.

Entry points for other apps: `event_authority.require` and the services in `services`.

## Main models

`Event`, `EventRegistration`, `EventRoleAssignment`, `HackathonTeam`, `EventSeries`, `HackathonApplication`,
`JudgingRound`, `SubmissionSnapshot`, `EventPage`, `AdmissionStage`, `EventMemberPresentation`, `EventOrder`. The app
has 220 models in all; these are the ones other tables refer to most.

## API routes and permission actions

| Route group | Routes | Who may call it |
| --- | --- | --- |
| `/api/v1/member/makerspaces/{makerspace_id}/events` | 90 | decided in the view, by space, record or role: see [views_completion.py](contributions/views_completion.py), [views_member.py](contributions/views_member.py), [views_application.py](hackathons/views_application.py) and 18 more |
| `/api/v1/admin/events/{pk}/certificates` | 15 | decided in the view, by space, record or role: see [issue_views.py](certificates/issue_views.py), [publication_views.py](certificates/publication_views.py), [signatory_views.py](certificates/signatory_views.py) and 1 more |
| `/api/v1/admin/events/{pk}/judging-rounds` | 14 | decided in the view, by space, record or role: see [views_definitions.py](judging/views_definitions.py), [views_l21b.py](judging/views_l21b.py), [views_pairwise.py](judging/views_pairwise.py) |
| `/api/v1/admin/makerspace/{makerspace_id}/events` | 14 | decided in the view, by space, record or role: see [views_booking_decision.py](views_booking_decision.py), [views_booking_decision_replacement.py](views_booking_decision_replacement.py), [views_equipment_desk.py](views_equipment_desk.py) and 6 more |
| `/api/v1/public/{makerspace_slug}/events` | 14 | decided in the view, by space, record or role: see [views_calendar.py](views_calendar.py), [views_event_share.py](views_event_share.py), [views_feedback_public.py](views_feedback_public.py) and 5 more |
| `/api/v1/admin/events/{pk}/roles` | 11 | decided in the view, by space, record or role: see [views_admin.py](contributions/views_admin.py), [views_completion.py](contributions/views_completion.py) |
| `/api/v1/admin/events/{pk}/mentor-rounds` | 10 | decided in the view, by space, record or role: see [views_configuration.py](mentoring/views_configuration.py), [views_operations.py](mentoring/views_operations.py) |
| `/api/v1/member/makerspaces/{makerspace_id}/event-registrations` | 10 | decided in the view, by space, record or role: see [views_calendar.py](views_calendar.py), [views_checkin.py](views_checkin.py), [views_equipment_desk.py](views_equipment_desk.py) and 6 more |
| `/api/v1/public/event-programmes` | 10 | decided in the view, by space, record or role: see [views_crew.py](contributions/views_crew.py), [views_public.py](contributions/views_public.py), [views_application.py](hackathons/views_application.py) and 5 more |
| `/api/v1/admin/events/{pk}/broadcasts` | 9 | decided in the view, by space, record or role: see [broadcast_views.py](programme/broadcast_views.py), [broadcast_views_extra.py](programme/broadcast_views_extra.py), [views_broadcasts.py](views_broadcasts.py) |
| `/api/v1/admin/events/{pk}/help` | 9 | decided in the view, by space, record or role: see [views_configuration.py](mentoring/views_configuration.py), [views_help.py](mentoring/views_help.py) |
| `/api/v1/admin/events/{pk}/application-stages` | 8 | decided in the view, by space, record or role: see [views_stage_reviews.py](hackathons/views_stage_reviews.py), [views_stages.py](hackathons/views_stages.py) |

369 more routes are in smaller groups. The full list, with request and response shapes, is the OpenAPI schema at
`/schema/`. A permission is named only when every route in the row always asks for it; for the rest, the linked view
decides. "Public" means no sign-in; such a route may still need a signed link, a code or a key.

## Background tasks and schedules

| Scheduled task | When |
| --- | --- |
| `extend_event_series_task` | hourly at minute 10 |
| `reconcile_asset_obligations_task` | every 5 minutes |
| `reconcile_event_id_cards_task` | every 15 minutes |
| `reconcile_event_storage_task` | daily at 04:25 UTC |
| `reconcile_stage_forms_task` | every 5 minutes |
| `recover_stage_files_task` | every 5 minutes |
| `resume_batches` | every minute |
| `resume_certificates` | every 5 minutes |
| `resume_scheduled_broadcasts` | every minute |
| `send_approval_digests_task` | every 30 minutes |
| `sweep_admission_deadlines_task` | every 5 minutes |
| `sweep_asset_deadlines_task` | every minute |
| `sweep_asset_retention_task` | every 5 minutes |
| `sweep_asset_work_task` | every minute |
| `sweep_contributor_maintenance_task` | every minute |
| `sweep_integrity_checks_task` | every 15 minutes |
| `sweep_judging_notices_task` | every minute |
| `sweep_order_checkouts_task` | every minute |
| `sweep_print_cleanup_task` | every 5 minutes |
| `sweep_stage_file_retention_task` | daily at 03:50 UTC |

Started on demand by the app: `event_broadcast_channels`, `process_batch`, `render_one`, `send_attendance_round_task`,
`process_asset_work_task`, `sweep_asset_lifecycle_task`, `resume_certificates_task`, `cleanup_print_jobs_task`,
`cleanup_programme_receipts_task`, `send_invite_updates_task`.

How each one behaves is in [background jobs](../../../docs/architecture/background-jobs.md).

## Signals sent and received

Sends none of its own. Receives `post_save` of `EventRegistration`, `post_save` of `HackathonTeam`, `post_save` of
`HackathonApplicationCohort`, `pre_delete` of `EventPageAsset`, `post_save` of `AuditLog`, `pre_delete` of
`'makerspaces.MemberProfile'`, `pre_delete` of `'makerspaces.MakerspaceMembership'`, `request_started`, `task_prerun`,
`task_postrun`.

## Settings, module and capability keys

- Module keys: `events`.
- Switches under those modules: `payments.events`, `charges.events`, `events.offline_checkin`, `events.invites`,
`events.account_registration`, `events.ticket_types`, `events.promo_codes`, `events.hackathons`, `events.mentoring`,
`events.mentor_rounds`, `events.volunteering`, `events.project_gallery` and 59 more in the capability definitions of
`makerspaces`.
- Settings read: `AUTH_COOKIE_SAMESITE`, `AUTH_COOKIE_SECURE`, `CERTIFICATE_SHARED_RENDERER`, `CLAMD_HOST`,
`CLAMD_MAX_SCAN_BYTES`, `CLAMD_PORT`, `CLAMD_TIMEOUT_SECONDS`, `CORS_ALLOWED_ORIGINS`, `EVENT_ASSET_CLAMAV_HOST`,
`EVENT_ASSET_CLAMAV_PORT`, `EVENT_ASSET_SCAN_BACKEND`, `EVENT_CHECKIN_CLOCK_SKEW_SECONDS`,
`EVENT_CHECKIN_ROSTER_LIFETIME_HOURS`, `EVENT_CHECKIN_ROSTER_MAX`, `EVENT_CHECKIN_SYNC_GRACE_HOURS`,
`EVENT_CHECKIN_WINDOW_AFTER_HOURS` and 20 more; also the shared `AWS_` storage settings. Meanings are in the
[environment reference](../../../docs/environment-reference.md).

## Constants

Some of its limits: `MAX_ASSETS` (100), `MAX_AUDIENCE_ORGANIZATIONS` (50), `MAX_AUDITS` (4,000), `MAX_BADGES` (200),
`MAX_BUCKETS` (96), `MAX_CANDIDATES` (500), `MAX_CERTIFICATE_PDF_BYTES` (41,943,040), `MAX_CHAIN` (50),
`MAX_CONFLICTS` (20), `MAX_CRITERIA` (10).

## Calls

`accounts`, `admin_api`, `apiclients`, `audit`, `backup`, `bookings`, `boxes`, `card_designs`, `core`, `encryption`,
`event_reimbursements`, `evidence`, `forms_schema`, `groupings`, `hardware_requests`, `integrations`, `inventory`,
`machines`, `maintenance`, `maker_formats`, `makerspaces`, `managed_hosting`, `notifications`, `operations`,
`organizations`, `payments`, `presence`, `separability`, `space_controls`, `storage_capabilities`, `tenant_migration`,
`tenant_rls`.

## Called by

`accounts`, `admin_api`, `apiclients`, `backup`, `bookings`, `card_designs`, `encryption`, `event_reimbursements`,
`hardware_requests`, `integrations`, `inventory`, `machines`, `maintenance`, `makerspaces`, `managed_hosting`,
`operations`, `organizations`, `payments`, `presence`, `separability`, `shop`, `tenant_migration`.

## When its module is off

With `events` off for a space, the matching routes answer 404 with the code `module_disabled` and the screens
disappear. Stored rows stay and come back when the module is switched on again. A deployment can leave the app out
completely by naming `events` in `TOMBSTONED_APPS`: routes, admin pages and schema entries go, while tables,
migrations and purge plans stay.

## Tests

`backend/tests/events/`.

Run them with `./scripts/dev.sh test --area events`.
