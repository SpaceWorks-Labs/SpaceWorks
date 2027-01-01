"""R14 lane C shard 01 (D07 area lane C: admin_api, accounts, audit): rows read from each handler's real authority code.

* `StaffMfaResetView.post`: the rule is `mfa_reset.rule_for` -> `security_settings.editor_via(actor, space) == SPACE` ->
  `is_space_manager_identity` (a recorded `identity` clause). A staff role without that identity is refused with its own code
  `mfa_reset_not_allowed` (`MfaResetNotAllowed`), not `permission_denied`: the `refusal_code` kind carries the code; the member
  is refused at the route. Body validation (reason) and the target lookup run before the rule, so the control is a real target.
* `ApiKeyRequestListCreateView` GET/POST: no tenant action. GET lists the caller's OWN requests; POST needs an ACTIVE STAFF-track
  membership in the named space (`perform_create`; the superadmin branch is outside the catalogue). Any staff role with standing
  is admitted, a role with no staff action is refused at the route: `staff_track` (adapters/d07_kinds_r14c).
* `MakerspaceDomainSettingsView` GET/PATCH: the domain in the PATH picks the one action (`DOMAINS[domain].action`); the census
  binds `bookings` -> manage_bookings (`d07_subject_builders_r14c`). Authority is one `scope_by_action` (`filter`). PRODUCT DEFECT
  (reported): standing without the action is the 404 of an empty queryset, not the 403 of 593(1) (`views_domain_settings.py:55-59`).
  PATCH carries an empty `features`/`settings` change, so no per-key settings authority is asked.
* Email templates (`views_email_templates_common._resolve_makerspace`): the stream picks the actions (`STREAM_ACTIONS`); the census
  binds the `membership` stream (manage_makerspace only, no settings module, no capability). A resolved space is one
  `makerspaces_for_actions` (`filter`); standing without it is `PermissionDenied` (403, 593 honoured). The LIST view tries every
  stream and shows those that resolve, so it is the union of all stream actions (`any_except` with no exclusion = any of them);
  PRODUCT DEFECT (reported): a staff role holding none of the seven answers 404 (`Http404` when no stream resolves,
  `views_email_templates_space.py:56-58`). The machine-type routes only exist for the `maintenance` stream
  (manage_machines | manage_makerspace); a type-scoped Machine Manager reaches a type inside its scope.
* `ReturnPolicyView` GET/PATCH: manage_makerspace OR edit_inventory (`POLICY_ACTIONS`), then `request_workflow` module gate;
  standing without either is 403 after the module gate. PATCH changes `default_loan_days` (rental timing, the Inventory Manager's
  fixed exception), authorised per key by `settings_authority` (inventory).
* `MakerspaceListCreateView.get`: the switcher list is `makerspaces_for_actions(ROLE_GRANTABLE_ACTIONS)`, the union of every action a
  role may hold, so every staff role with a surface reads its space; the Space Manager's own VIEW_INVENTORY read widens the
  serializer. A role with none gets an empty 200 (no 403). POST is inline superadmin (`adapters/d07_inline_superadmin`).
* `MembershipListCreateView.post`: `views_roles._makerspace` = `scope_by_visibility_or_action(MANAGE_MAKERSPACE)` then `can`
  (403 with standing). The community role set is validated afterwards (`can_assign_roles`).
* `NotificationRecipientRulesView` GET/PUT: `_access` = `can(MANAGE_MAKERSPACE)`, else the delegated-recipient feature AND a
  machine-only role with a reach: the `delegated_machine` kind (see `adapters/d07_kinds_r14c`).
* `AuditLogListView.get` / `ActivityListView.get`: the audit-reader tenant scope `audit_reader_spaces` =
  `makerspaces_for_actions(VIEW_AUDIT, *READER_ACTIONS)`; rows are then narrowed by area (`area_scope._space_q` reads the whole
  action set to PLACE rows, which only shapes the page). PRODUCT DEFECT (reported): a staff role with none of those actions gets an
  empty 200 page where 593(2) wants 403 (`audit/area_scope.py:114-120` `scope_audit_tenants` returns `queryset.none()`).
"""
from apps.accounts.rbac_actions import ROLE_GRANTABLE_ACTIONS


def _names(actions):
    return tuple(sorted(str(getattr(action, "value", action)) for action in actions))


# Every action some email-template stream resolves with (`views_email_templates_common.STREAM_ACTIONS`); pinned by a drift test.
EMAIL_STREAM_ACTIONS = ("edit_inventory", "manage_bookings", "manage_devices", "manage_events", "manage_machines",
                        "manage_makerspace", "manage_printing")
_A, _AD = "apps.accounts.", "apps.admin_api."
_EMAIL = _AD + "views_email_templates_"
_SPACE = (("filter", ("manage_makerspace",)),)
_TYPE = (("filter", ("manage_machines", "manage_makerspace")),)
_AUDIT = (("audit_reader", ()),)

ROWS = (
    (_A + "views_mfa_reset", "StaffMfaResetView", "POST", (("identity", ()), ("refusal_code", ("mfa_reset_not_allowed",)))),
    (_AD + "api_key_request_views", "ApiKeyRequestListCreateView", "GET POST", (("staff_track", ()),)),
    (_AD + "views_domain_settings", "MakerspaceDomainSettingsView", "GET PATCH", (("filter", ("manage_bookings",)),)),
    (_EMAIL + "space", "EmailTemplateListView", "GET", (("any_except", EMAIL_STREAM_ACTIONS),)),
    (_EMAIL + "space", "EmailTemplateDetailView", "GET PATCH", _SPACE),
    (_EMAIL + "space", "EmailTemplateResetView", "POST", _SPACE),
    (_EMAIL + "space", "EmailTemplatePreviewView", "POST", _SPACE),
    (_EMAIL + "types", "MachineTypeEmailTemplateDetailView", "GET PATCH", _TYPE),
    (_EMAIL + "types", "MachineTypeEmailTemplateResetView", "POST", _TYPE),
    (_AD + "views_loan_policy", "ReturnPolicyView", "GET", (("any_except", ("manage_makerspace", "edit_inventory")),)),
    (_AD + "views_loan_policy", "ReturnPolicyView", "PATCH",
     (("any", ("manage_makerspace", "edit_inventory")), ("settings_authority", ("inventory", "default_loan_days")))),
    (_AD + "views_makerspaces", "MakerspaceListCreateView", "GET", (("any_except", _names(ROLE_GRANTABLE_ACTIONS)),)),
    # The plain list asks manage_members; only `?has_active_card` also asks scan_member_cards (`_filter_by_card` returns first
    # without it), which the deriver cannot tell apart. tests/admin_api/test_member_list_card_filter_role.py proves that refusal.
    (_AD + "views_memberships", "MembershipListCreateView", "GET",
     (("all", ("manage_members",)), ("filter", ("view_finance",)))),
    (_AD + "views_memberships", "MembershipListCreateView", "POST", (("all", ("manage_makerspace",)),)),
    (_AD + "views_recipient_rules", "NotificationRecipientRulesView", "GET PUT", (("delegated_machine", ("manage_makerspace",)),)),
    (_AD + "views_users", "AuditLogListView", "GET", _AUDIT),
    ("apps.audit.views_activity", "ActivityListView", "GET", _AUDIT),
)
