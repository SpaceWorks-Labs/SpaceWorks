"""R14 lane D shard 01 (D07-R14D): events operations, each read from its handler (decision 1066).

* `EventLoanContextView` (`events/views_loan_context.py`, `hardware_requests/loan_context_access.require_request_actor`): the
  request route is gated by `accept_request`, the direct-loan route by `issue_direct_loan` (a 403 after the request_workflow
  module and the loan feature, 593/673); every verb then needs the EVENT arm `manage_events`: with no linked event the GET
  answers `can(MANAGE_EVENTS)` or a flat 404 (`loan_context_services._view`), and PUT/DELETE authorize `MANAGE_REGISTRATIONS`
  on the event (`event_authority.can_manage_grants` -> manage_events). One class, two URL names: ROUTE rows.
  A role holding the request action but NOT manage_events (Inventory Manager; Handover on the direct-loan route) gets 404:
  rule 1069 (base action held, reach missing = 404), so this is not a defect.
* `AdminMachineUseEventView.get/put` (`events/views_machine_use.py`): module `machines`, then `machine_use_services.may_manage`
  = in-scope `manage_machines` (or the type manager); standing without it is 403 (`deny_local`, 593). Lane
  D07-DEFECTS-593 owns the view; the row follows rule 1069 (base action held, reach missing = 404).
* Judge routes (`judging/views_scoring.py`, `views_pairwise.py`): `event_authority.get_event(.., "judge")`: the tenant arm is
  `manage_events` (403 for staff standing without it), and then `conflicts.require_assignment` / `pairwise_workflow.actor_judge`
  hide every assignment that is not the caller's own (flat 404, "a full manager still cannot score someone else's assignment").
  The census builds the assignment for the Space Manager (the judge), so another manage_events holder (Event Manager) is a
  stranger: `owned` (gate first, stranger hidden).
* Review panel (`hackathons/views_stage_reviews.py`, `admission_stage_review.py`): no tenant action at all; the panel seat
  (`on_panel`) is the authority and everyone else reads 404 like an unknown stage; `my-application-reviews` is a list of the
  caller's own stages (empty for a stranger). `owned` with no real action.
* `AssetDownloadView` staff stream (`contracts/read_registration.admin_read_purpose`): `manage_hackathon` (-> manage_events),
  else a judge of the snapshot, else `deny_local` 403 (593); a judge is not a catalogue role, so the row is `grant`.
"""
_E = "apps.events."
_LOAN = _E + "views_loan_context"
# Rule 1069: a role holding the base action (accept_request / issue_direct_loan) whose reach lacks the event arm
# (manage_events) is told the context does not exist (404); only a role without the base action is 403. The census owner
# is the Space Manager, who holds both, so `owned` (gate first, stranger hidden) states exactly that.
LOAN_REQUEST = (("owned", ("accept_request",)),)
LOAN_DIRECT = (("owned", ("issue_direct_loan",)),)
JUDGE = (("owned", ("manage_events",)),)
PANEL = (("owned", ()),)
GRANT_EVENTS = (("grant", ("manage_events",)),)

# Rule 1069 (`views_machine_use._resolve`): base action manage_machines OR manage_bookings, else 403 (`deny_local`); a holder whose
# machine reach does not cover the subject (a Booking Manager) is told it does not exist (404); machine reach admits.
MACHINE_USE = (("owned", ("any_of", "reach=manage_machines", "manage_machines", "manage_bookings")),)

ROUTE_ROWS = (
    (_LOAN, "EventLoanContextView", "GET PUT DELETE", "admin-request-event-context", LOAN_REQUEST),
    (_LOAN, "EventLoanContextView", "GET PUT DELETE", "admin-direct-loan-event-context", LOAN_DIRECT),
)

ROWS = (
    (_E + "views_machine_use", "AdminMachineUseEventView", "GET PUT", MACHINE_USE),
    (_E + "judging.views_scoring", "AssignmentDetail", "GET", JUDGE),
    (_E + "judging.views_scoring", "AssignmentScore", "POST", JUDGE),
    (_E + "judging.views_scoring", "AssignmentRank", "POST", JUDGE),
    (_E + "judging.views_pairwise", "PairwiseNext", "POST", JUDGE),
    (_E + "judging.views_pairwise", "PairwiseCompare", "POST", JUDGE),
    (_E + "judging.views_pairwise", "PairwiseSkip", "POST", JUDGE),
    (_E + "judging.views_pairwise", "PairwiseRecuse", "POST", JUDGE),
    (_E + "hackathons.views_stage_reviews", "MyStageAssignmentsView", "GET", PANEL),
    # 1290 sweep: keep panel-only submission and expect a typed refusal for standing staff; backend/apps/events/hackathons/admission_stage_review.py:35-45
    (_E + "hackathons.views_stage_reviews", "MyStageReviewSubmitView", "POST", (("owned", ("staff_refusal",)),)),
    (_E + "hackathons.views_stage_reviews", "MyReviewStagesView", "GET", (("owned", ("empty_others",)),)),
    # 1290 sweep: event authority admits the command, and an actor's sponsor track separately admits the project; backend/apps/events/judging/views_sponsors.py:67-74 and backend/apps/events/judging/sponsors.py:11-35
    (_E + "judging.views_sponsors", "SponsorWinnerProposal", "POST", (("owned", ("manage_events",)),)),
    (_E + "submissions.views_downloads", "AssetDownloadView", "GET", GRANT_EVENTS),
)
