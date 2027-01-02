"""R12 shard 01 (D07-CLASSIFY, chunk 1): rows read from each handler's real authority code.

* `SecuritySettingsView.patch`: `_space`/`service.editor_via` -> `rbac.is_space_manager_identity` (superadmin or the space's
  Space Manager); the sibling GET row is already `identity` (r7). Refusal is a plain `PermissionDenied`.
* `RequestBulkDecideView` / `BookingBulkDecideView` / `RegistrationBulkDecideView`: the request-level gate
  (`admin_api/bulk_decision_gates.py`) is `_holds` = `rbac.makerspaces_for_action(actor, ACCEPT_REQUEST | MANAGE_BOOKINGS |
  MANAGE_EVENTS)`, a scope lookup, so the row is `filter`; the request bulk row names `accept_request` (the decision in the
  path is accept | reject; no catalogue role holds one of the two without the other). Standing without the action is 403 via
  `refuse_actor` -> `deny_local` after the module gate, otherwise 404.
* `NotificationRecipientRulesView` GET/PUT: NOT classified (a first row `all manage_makerspace` was wrong). `_access` also admits a
  machine-only delegate (`notifications.delegated_recipients` + `role_scope.is_machine_only`), and the runtime matrix showed the
  Machine Manager answered 200 on GET. Delegation is documented behaviour (INVARIANTS Machine scoping), so the route needs a
  delegation-aware kind, not a single action.
* `StaffRoleListCreateView.post`: `staff_account_services.grant` / `services_staff_invitations.issue` both open with
  `scoped_space` (`gate_local_action(MANAGE_MAKERSPACE)` = a recorded `can` plus a `scope_by_action`), the same two
  clauses the derived GET/PATCH/revoke/restore siblings carry.
* `MakerspaceDetailView` GET/PATCH: `get_queryset` is one `rbac.scope_by_action` (VIEW_INVENTORY for reads, MANAGE_MAKERSPACE for
  PATCH). PRODUCT DEFECT (reported, not changed): a staff member with standing and without the action gets the plain 404 of an
  empty queryset, not the 403 of 593(1) (`views_makerspaces.py:172-180`; the sibling `InventoryDetailView` PATCH uses
  `scope_by_action_or_local_staff` for exactly this).
* `JobSettingsView`: `_visible_makerspace(MANAGE_MACHINES)` is `can(MANAGE_MACHINES)` after the `machine_service` module
  gate. PUT changes intake, so its `job_requests.accepts` setting also needs delegation for a Machine Manager.
* `CardApprovalLevelsView.put`: `_space` = `can(APPROVE_CARD_DESIGNS) or can(MANAGE_MEMBER_CARDS)` (else `deny_local`), then
  `assert_setting_write(<group module>, "card_designs.approval")` (the module comes from the body's group: `*`).
* `SpaceCardBrandKitView` GET/PUT and `CardTemplateCollectionView.post`: `template_access.space_for` = any of MANAGE_MEMBER_CARDS /
  MANAGE_ID_PROGRAMMES / MANAGE_EVENTS (`deny_local` otherwise). GET widens to `can_edit` on an event design of the space
  (an organiser); no catalogue role without the three actions holds that.
* Event money reads (`PrizePayouts` GET, `DepositSettlement` GET, `PeoplesChoicePayouts` GET, `PrizeClaims` GET): `payouts.may_record`
  = `can(RECORD_PAYMENT) or can(MANAGE_EVENTS)` (finance_event / event_for_money / require_recorder), the r11 `_RECORD` shape.
  PRODUCT DEFECT (reported): `PrizePayouts` GET answers a flat `Http404` to local staff holding neither action
  (`judging/payouts.py:183`), not the 403 of 593(1).
"""
_RECORD = (("any", ("record_payment", "manage_events")),)
_CARDS = (("any", ("manage_member_cards", "manage_id_programmes", "manage_events")),)
_STAFF = (("all", ("manage_makerspace",)), ("filter", ("manage_makerspace",)))
_J = "apps.events.judging."

ROWS = (
    ("apps.admin_api.views_security_settings", "SecuritySettingsView", "PATCH", (("identity", ()),)),
    ("apps.admin_api.bulk_decisions", "RequestBulkDecideView", "POST", (("filter", ("accept_request",)),)),
    ("apps.admin_api.bulk_decisions", "BookingBulkDecideView", "POST", (("filter", ("manage_bookings",)),)),
    ("apps.admin_api.bulk_decisions", "RegistrationBulkDecideView", "POST", (("filter", ("manage_events",)),)),
    ("apps.admin_api.views_staff_roles", "StaffRoleListCreateView", "POST", _STAFF),
    ("apps.admin_api.views_makerspaces", "MakerspaceDetailView", "GET", (("filter", ("view_inventory",)),)),
    ("apps.admin_api.views_makerspaces", "MakerspaceDetailView", "PATCH", (("filter", ("manage_makerspace",)),)),
    # 1290 sweep: record the changed intake field's write authority; backend/apps/admin_api/views_machine_job_board.py:124-160
    ("apps.admin_api.views_machine_job_board", "JobSettingsView", "PUT",
     (("all", ("manage_machines",)), ("settings_authority", ("machines", "job_requests.accepts")))),
    ("apps.card_designs.views_approval", "CardApprovalLevelsView", "PUT",
     (("any", ("approve_card_designs", "manage_member_cards")), ("settings_authority", ("*", "card_designs.approval")))),
    ("apps.card_designs.views_brand_kit", "SpaceCardBrandKitView", "GET PUT", _CARDS),
    ("apps.card_designs.views_templates", "CardTemplateCollectionView", "POST", _CARDS),
    (_J + "views_l21b", "PrizePayouts", "GET", _RECORD),
    (_J + "views_money", "DepositSettlement", "GET", _RECORD),
    (_J + "views_peoples_choice", "PeoplesChoicePayouts", "GET", _RECORD),
    (_J + "views_prize", "PrizeClaims", "GET", _RECORD),
)
