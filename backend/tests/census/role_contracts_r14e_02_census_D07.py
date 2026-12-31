"""D07: the routes added up to 31 December 2026, read from each handler (who may call it, for which space).

Every row's right is asked for the space of the addressed object, and a foreign object is answered like a missing one:

* desk and member records (`views_community_minors`, `views_guest_invitations`, `views_member_privacy_requests`,
  `views_smart`): `staff_space` / `_makerspace` = local visibility, then `can(MANAGE_MEMBERS)`; the row is then taken from a
  queryset of that space (`_minors`, `guest_pass_staff_invites.listed`, `_person` + `subject_jobs`), else 404.
* setup areas: `gate_local_action(MANAGE_MAKERSPACE)`; the write also refuses staff limited to one unit.
* events: `_manageable_registration` (visible events, then `event_authority.require`, then the unit), `organiser_card` /
  `organiser_event`, `ProgrammeView.event`, and `_StaffOrderView.order` -> `_manageable_event` for the order's own event.
* lending: `_makerspace_for_action` + `_require` for the due time; `_scoped_action_request` for declare-lost;
  `_staff_space` plus a `scope_by_action` queryset (every id must be a loan of that space) for reminders.
* operations: `gate_local_action` then `scope_by_action`; products and count lines are taken from that space or batch.
* `SubjectExportListView.post` is the caller's own file (`own_data_membership`, else 404); the `manage_members` in
  `subject_services` belongs to the branch for a file staff prepare.
* price drop: `require_queue`, then `can(VIEW_FINANCE)`, then whole-space standing.
"""
_A, _E, _H = "apps.admin_api.", "apps.events.", "apps.hardware_requests."
_MEMBERS = (("all", ("manage_members",)),)
_SPACE = (("all", ("manage_makerspace",)),)
_EVENT = (("grant", ("manage_events",)),)
_REGISTRATION = (("filter", ("manage_events",)), ("grant", ("manage_events",)))

ROWS = (
    (_A + "views_community_minors", "MinorGuardianLinkView", "POST", _MEMBERS),
    (_A + "views_guest_invitations", "GuestInvitationListView", "GET", _MEMBERS),
    (_A + "views_guest_invitations", "GuestInvitationWithdrawView", "POST", _MEMBERS),
    (_A + "views_member_privacy_requests", "MemberDataExportDownloadView", "POST", _MEMBERS),
    (_A + "views_member_privacy_requests", "MemberDataExportView", "GET POST", _MEMBERS),
    (_A + "views_member_privacy_requests", "MemberErasureRecordView", "POST", _MEMBERS),
    (_A + "views_setup_areas", "MakerspaceSetupAreasView", "GET POST", _SPACE),
    ("apps.data_export.subject_views", "SubjectExportListView", "POST", (("self", ()),)),
    ("apps.event_reimbursements.views_admin", "StaffClaimView", "GET",
     (("any_except", ("manage_events", "view_finance")),)),
    (_E + "id_cards_views", "EventIdCardReissueView", "POST", _EVENT),
    (_E + "mentoring.views_help", "AdminHelpTeamsView", "GET", _EVENT),
    (_E + "views_badge_prints", "EventBadgeDeskView", "POST", _EVENT),
    (_E + "views_registration_requote", "EventRegistrationRequoteView", "POST", _REGISTRATION),
    (_E + "views_staff_tools", "EventRegistrationAnswersView", "GET", _REGISTRATION),
    (_E + "views_ticketing_staff", "EventOrderSeatGiveBackView", "POST", _EVENT),
    (_E + "views_ticketing_staff", "EventRegistrationCollectPaymentView", "GET", _REGISTRATION),
    ("apps.groupings.views_smart", "SmartQuestionListView", "GET", _MEMBERS),
    (_H + "direct_loan_due_views", "DirectLoanDueView", "GET", (("all", ("issue_direct_loan",)),)),
    (_H + "lost_views", "DeclareLostView", "POST", (("filter", ("return_request",)),)),
    (_H + "manual_reminder_views", "SendRemindersView", "POST",
     (("all", ("return_request",)), ("filter", ("return_request",)))),
    ("apps.operations.views_qr_batch_bulk", "QrPrintBatchBulkItemsView", "POST",
     (("all", ("manage_qr",)), ("filter", ("manage_qr",)))),
    ("apps.operations.views_stocktake_cancel", "StocktakeLineDeleteView", "DELETE", (("filter", ("edit_inventory",)),)),
    ("apps.payments.views_price_drop_items", "PriceDropOpenItemsView", "GET", (("all", ("view_finance",)),)),
)
