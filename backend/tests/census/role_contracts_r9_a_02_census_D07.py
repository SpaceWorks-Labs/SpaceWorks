"""R9 lane A shard 02 (round 9): event-authority views, all `grant manage_events` like their reviewed siblings.

Every view here resolves its event through `event_authority` (`get_event(...)` / `can(...)` / `require(...)`), which
reaches tenant `MANAGE_EVENTS` through `rbac.can` for a staff actor; the siblings in the same files are already
`grant manage_events` rows (hackathon review/config/stages, mentoring operations, staged-form admin, submission gallery).
* hackathon applications list: `AdminView.admin_target` -> `get_event(review_applications)`; the per-assignment reviewer
  branch only narrows rows afterwards.
* mentoring analytics: `AdminView.event` -> `get_event(permission)` before `analytics.summary`'s mentor fallback.
* submissions: every stage / amend / triage / shortlist command runs `boundary().locked(action=...)`, whose preflight does
  `get_event(..., "manage_hackathon")` for the staff actions (`amend`, `triage`, `admin_read`, `stage_edit`,
  `stage_shortlist`, `stage_extension`); integrity reads do `get_event(VIEW)` then `can(manage_hackathon)` or `judge`.
* event card sheet preview: `organiser_event` -> `get_event(EDIT_DETAILS)`; event-card cut-outs: `organiser_card` ->
  `organiser_event` (same resolver as the already-reviewed event-card staff photo).
* staged-form assignment list: `event_authority.can(manage_registrations)` OR VIEW_FINANCE -> `any`.
"""
_GRANT = (("grant", ("manage_events",)),)
_S = "apps.events.submissions."

ROWS = (
    ("apps.events.hackathons.views_review", "ApplicationListView", "GET", _GRANT),
    ("apps.events.mentoring.views_operations", "AnalyticsView", "GET", _GRANT),
    ("apps.events.staged_forms.views_admin", "StageAssignmentListView", "GET",
     (("any", ("manage_events", "view_finance")),)),
    ("apps.events.id_cards_preview", "EventCardSheetPreviewView", "POST", _GRANT),
    ("apps.card_designs.views_cutout", "EventIdCardCutoutView", "GET POST PATCH DELETE", _GRANT),
    (_S + "views_stages", "SubmissionStagesView", "GET PUT", _GRANT),
    (_S + "views_stages", "StageShortlistPreviewView", "POST", _GRANT),
    (_S + "views_stages", "StageShortlistApplyView", "POST", _GRANT),
    (_S + "views_stages", "StageShortlistPromoteView", "POST", _GRANT),
    (_S + "views_stages", "StageExtensionView", "POST", _GRANT),
    (_S + "views_stages", "StageTriageView", "POST", _GRANT),
    (_S + "views_projects", "AmendView", "POST", _GRANT),
    (_S + "views_projects", "TriageView", "POST", _GRANT),
    (_S + "views_integrity", "SubmissionIntegrityListView", "GET", _GRANT),
    (_S + "views_integrity", "SubmissionIntegrityView", "GET", _GRANT),
)
