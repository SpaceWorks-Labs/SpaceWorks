"""R12 shard 02 (D07-CLASSIFY, chunk 2): rows read from each handler's real authority code (static, runtime UNRUN).

* events programme staff reads/writes behind `event_authority.get_event/require` (judging prize money, sponsor track,
  mentoring help queue, submissions shortlist/reinstate): the tenant arm is `can(MANAGE_EVENTS)` (a resource grant is
  the other arm), so the row is `grant manage_events`, exactly like the r9/r10 events rows. Staff standing without it is
  403 (`visible_events` finds the row for local staff, `require` raises PermissionDenied).
  - `PrizeOutcomes` / `PrizePool` GET: `prize_access.finance_event` -> `payouts.may_record` = `can(RECORD_PAYMENT) or
    can(MANAGE_EVENTS)` -> `any(record_payment, manage_events)` (same row as r11's deposit / prize-claim commands).
  - `AssignmentList` GET: `admin_event(..., "judge")` then rows narrowed to the caller's own judge assignments; the gate is
    the events authority. (Assignment detail / score / rank are NOT classified: `conflicts.require_assignment` answers 404
    to everyone who is not the assigned judge, including a manager - see the report.)
  - `AssignedSponsorListView`, `SponsorSubmissions`, `SponsorResumeDownload`: `admin_event(..., "view_sponsor_track")`.
  - `AdminHelp{Collection,Comments,Detail}View` GET: `ProgrammeView.event` admin branch = `get_event(..., "mentor_queue")`.
  - `submissions.StageShortlistView` GET / `ReinstateView` POST: `boundary().locked(action=admin_read|triage)` ->
    `event_authority.require(actor, event, "manage_hackathon")`.
* `StageStaffFileDownloadView`: `upload_reads.authorize(staff=True)`: finance = `can(VIEW_FINANCE)`; organizer =
  `can(VIEW_AUDIT) and (can(MANAGE_EVENTS) or registrations grant)`; else 403. Only the Space Manager holds either arm
  among the catalogue roles, so the row is `all view_finance` (the organizer arm needs two actions an `any` cannot AND).
* groupings structure (`views_structure`): `staff_space(.., "groupings", MANAGE_MEMBER_UNITS)` -> `_makerspace` = `can(action)`;
  list GET uses VIEW_MEMBER_UNITS. `views_assign`: member groupings = `can(MANAGE_MEMBERS)` + `scope_by_action` on the
  membership rows (filter); staff scope = `can(MANAGE_MEMBER_UNITS)` + `scope_by_action` over staff-track rows.
* `LoanReservationPolicyView`: `_staff_space(EDIT_INVENTORY)` = `scope_by_visibility_or_action` + `require_action`; PUT adds
  `assert_setting_write(.., "inventory", <changed key>)` (settings_authority; module `inventory`).
* integrations `contract_space(manager=True)`: `rbac.is_space_manager_identity` -> `identity` (contract test, Discord /
  Mattermost installation, Slack install start, Twilio WhatsApp template refresh).
* `TemplateApplyView.post`: `_manager_space` (module, then `can(MANAGE_MACHINES)`); a new machine type is
  `template_apply._new_type` = Space Manager identity only, so a Machine Manager is refused at the second gate.
* machine tag-out: `resolve_machine` (machine-scope filter) then `can_operate_machine` / `can_manage_machine`, whose admin
  tier is `can(MANAGE_MACHINES)` -> `filter` + `machine` like `MachineSetStatusView`.
* `TechnicianDefaultsView.post`: same `areas.manages_any` directory gate as the already-classified GET (r8_b_01).
"""
_G = (("grant", ("manage_events",)),)
_MONEY = (("any", ("record_payment", "manage_events")),)
_E = "apps.events."
_GRP = "apps.groupings."
_MACH = (("filter", ("manage_machines",)), ("machine", ("manage_machines",)))
_UNITS = (("all", ("manage_member_units",)),)
_SPACE_MANAGER = (("identity", ()),)
_CHAT = "apps.integrations."

ROWS = (
    (_E + "judging.views_prize", "PrizeOutcomes", "GET", _MONEY),
    (_E + "judging.views_prize", "PrizePool", "GET", _MONEY),
    (_E + "judging.views_scoring", "AssignmentList", "GET", _G),
    (_E + "judging.views_sponsor_discovery", "AssignedSponsorListView", "GET", _G),
    (_E + "judging.views_sponsors", "SponsorResumeDownload", "GET", _G),
    (_E + "judging.views_sponsors", "SponsorSubmissions", "GET", _G),
    (_E + "mentoring.views_help", "AdminHelpCollectionView", "GET", _G),
    (_E + "mentoring.views_help", "AdminHelpCommentsView", "GET", _G),
    (_E + "mentoring.views_help", "AdminHelpDetailView", "GET", _G),
    (_E + "staged_forms.views_uploads", "StageStaffFileDownloadView", "GET", (("all", ("view_finance",)),)),
    (_E + "submissions.views_reinstate", "ReinstateView", "POST", _G),
    (_E + "submissions.views_stages", "StageShortlistView", "GET", _G),
    (_GRP + "views_assign", "MembershipGroupingsView", "GET PUT",
     (("all", ("manage_members",)), ("filter", ("manage_members",)))),
    (_GRP + "views_assign", "StaffGroupingScopeView", "GET PUT",
     (("all", ("manage_member_units",)), ("filter", ("manage_member_units",)))),
    (_GRP + "views_structure", "GroupingDimensionListView", "GET", (("all", ("view_member_units",)),)),
    (_GRP + "views_structure", "GroupingDimensionListView", "POST", _UNITS),
    (_GRP + "views_structure", "GroupingDimensionDetailView", "PATCH", _UNITS),
    (_GRP + "views_structure", "GroupingDimensionArchiveView", "POST", _UNITS),
    (_GRP + "views_structure", "GroupingDimensionRestoreView", "POST", _UNITS),
    (_GRP + "views_structure", "GroupingValueCreateView", "POST", _UNITS),
    (_GRP + "views_structure", "GroupingValueDetailView", "PATCH", _UNITS),
    (_GRP + "views_structure", "GroupingValueArchiveView", "POST", _UNITS),
    (_GRP + "views_structure", "GroupingValueRestoreView", "POST", _UNITS),
    ("apps.hardware_requests.loan_depth_views", "LoanReservationPolicyView", "GET", (("all", ("edit_inventory",)),)),
    ("apps.hardware_requests.loan_depth_views", "LoanReservationPolicyView", "PUT",
     (("all", ("edit_inventory",)), ("settings_authority", ("inventory",)))),
    (_CHAT + "notification_api_delivery", "ContractTestView", "POST", _SPACE_MANAGER),
    (_CHAT + "notification_discord_urls", "DiscordInstallationView", "POST", _SPACE_MANAGER),
    (_CHAT + "notification_mattermost_urls", "MattermostInstallationView", "POST", _SPACE_MANAGER),
    (_CHAT + "notification_slack_views", "SlackInstallStartView", "POST", _SPACE_MANAGER),
    (_CHAT + "notification_wa_twilio_views", "TwilioWhatsAppTemplateRefreshView", "POST", _SPACE_MANAGER),
    ("apps.machines.views_consumable_profiles", "TemplateApplyView", "POST",
     (("all", ("manage_machines",)), ("identity", ()))),
    ("apps.machines.views_tagout", "MachineTagOutView", "GET POST", _MACH),
    ("apps.machines.views_tagout", "MachineTagOutReleaseView", "POST", _MACH),
    ("apps.maintenance.repairs.views_contacts", "TechnicianDefaultsView", "POST",
     (("any", ("manage_machines", "edit_inventory", "manage_bookings")),)),
)
