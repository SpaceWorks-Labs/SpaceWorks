"""R7 shard 01 (decision 724): rows that use the round-7 kinds, each read from the real handler.

* `settings_authority` writes (module, key) go through `settings_authority.assert_setting_write`; the clause before it is
  the handler's own space gate (a role refused there keeps 403 `permission_denied`; a role that passes it but has no
  delegation answers 403 `setting_not_delegated`):
  - `FinancialYearView PUT`: `_readable_space` = ANY of MANAGE_MAKERSPACE / MANAGE_MEMBERS / VIEW_FINANCE, then the finance
    setting `finance.financial_year_start_month` (Space Manager only, never delegable).
  - `DonationSettingsView PUT`: `staff_space` -> `read_action` = ANY of MANAGE_DONATIONS / VIEW_FINANCE, then the finance
    setting `finance.donations` (the Fundraising role passes the gate and is `setting_not_delegated`).
* `standing_only`: `AttentionView.get` and `ScheduleView.get` resolve the space with `scope_by_makerspace(...)` over the
  servable queryset (standing, else 404) and then only SHAPE the payload per the caller's own actions (counters / layers);
  nothing refuses a role that has standing. The matrix runs the real request for every role, so a hidden gate turns red.
* `identity`: security settings and PII-window reads are `security_settings.editor_via(...)` = this space's Space Manager
  (or a platform superadmin) -> `is_space_manager_identity`; everyone else is 403 `permission_denied`.
  (The lock routes and PII open/close are superadmin-only without an IsActiveSuperAdmin class, so the Space Manager control
  cannot succeed; PATCH security settings needs a recent-reauth stamp. Neither is expressible, left as named gaps.)
"""
_FIN = ("manage_makerspace", "manage_members", "view_finance")
_DON = ("manage_donations", "view_finance")

ROWS = (
    # 1290 sweep: an Event Manager needs the explicit embed settings delegation after the tenant event gate; backend/apps/events/views_event_surface_settings.py:64-75 and embed_policy.py:26-31
    ("apps.events.views_event_surface_settings", "EventEmbedPolicyView", "PUT",
     (("all", ("manage_events",)), ("settings_authority", ("events", "event_embed_policy")))),
    # 1290 sweep: the event settings delegation is tested by a real report-switch change; backend/apps/events/views_event_surface_settings.py:112-122 and report_switches.py:41-54
    ("apps.events.views_event_surface_settings", "EventReportSwitchesView", "PATCH",
     (("all", ("manage_events",)), ("settings_authority", ("events", "reports.event_pdf")))),
    ("apps.admin_api.views_financial_year", "FinancialYearView", "PUT",
     (("any", _FIN), ("settings_authority", ("finance", "finance.financial_year_start_month")))),
    ("apps.payments.donations.views_staff", "DonationSettingsView", "PUT",
     (("any", _DON), ("settings_authority", ("finance", "finance.donations")))),
    ("apps.operations.views_attention", "AttentionView", "GET", (("standing_only", ()),)),
    ("apps.operations.views_schedule", "ScheduleView", "GET", (("standing_only", ()),)),
    ("apps.admin_api.views_security_settings", "SecuritySettingsView", "GET", (("identity", ()),)),
    ("apps.accounts.views_pii_access", "PiiAccessView", "GET", (("identity", ()),)),
)
