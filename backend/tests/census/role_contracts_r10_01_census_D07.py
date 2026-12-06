"""R10 shard 01 (D07 closer, round 10): rows read from each handler's real authority code (static).

* Grafana (`analytics/grafana_api.py`): the same access rules as the Metabase rows reviewed in round 8 -
  `self.viewer` = `access.viewer_scope` = `rbac.can(VIEW_ANALYTICS)` (summary, embed, render); `self.manager` =
  `access.manager_scope` = `rbac.is_space_manager_identity` (connection, token, test, bundle). Standing without the
  authority answers 403 `permission_denied`.
* Event programme `AdminView` reads (contributions + mentoring): `ProgrammeView.event` -> `event_authority.get_event(...)`,
  the same resource gate (`grant manage_events`: the tenant action or a per-event grant) the derived POST/PATCH siblings of
  these classes already carry through `commands.run`; the base-class method hides it from the deriver on GET.
* `SpaceEventInsightsView.get`: `rbac.can(MANAGE_EVENTS)`; product fix (593(1)/733, fresh review): local staff without it
  answered a flat 404, now `deny_local` after the events module / `events.space_insights` switches (no standing keeps 404).
* notification channel settings (`integrations/notification_api_channels.py`): `contract_space(manager=True)` = the Space
  Manager identity (`rbac.is_space_manager_identity`) like the reviewed Slack/chat installation helper; standing without it
  answers 403.
* `MyRepairJobsView.get` / `MyMaintenanceView.get`: `space_for` (standing) + the area switches; the rows are shaped per
  caller afterwards (`authority.visible_issues`, `manager_may`/coverage), nothing refuses a role with standing.
* `RequestsHubView.get` (DEEP-UX-5, new route): `scope_by_makerspace` + `rbac.effective_actions` truthiness (404 only for a
  caller with no staff action at all); each source then SHAPES rows by the caller's own actions, so any role with
  standing is admitted and nothing refuses it (`standing_only`).
"""
_VIEW = (("all", ("view_analytics",)),)
_MANAGER = (("identity", ()),)
_GRANT = (("grant", ("manage_events",)),)
_G = "apps.analytics.grafana_api"
_C = "apps.events.contributions.views_admin"
_M = "apps.events.mentoring."

ROWS = (
    (_G, "GrafanaSummaryView", "GET", _VIEW),
    (_G, "GrafanaEmbedView", "GET", _VIEW),
    (_G, "GrafanaRenderView", "GET", _VIEW),
    (_G, "GrafanaConnectionView", "GET PATCH", _MANAGER),
    (_G, "GrafanaTokenView", "POST DELETE", _MANAGER),
    (_G, "GrafanaTestView", "POST", _MANAGER),
    (_G, "GrafanaBundleView", "GET", _MANAGER),
    (_C, "RolesView", "GET", _GRANT),
    (_C, "RoleDetailView", "GET", _GRANT),
    (_C, "ShiftsView", "GET", _GRANT),
    (_C, "PostingsView", "GET", _GRANT),
    (_M + "views_operations", "AssignmentsView", "GET", _GRANT),
    (_M + "views_operations", "RoundsView", "GET", _GRANT),
    (_M + "views_operations", "RoundDetailView", "GET", _GRANT),
    (_M + "views_configuration", "HelpTypesView", "GET", _GRANT),
    (_M + "views_configuration", "HelpTypeDetailView", "GET", _GRANT),
    (_M + "views_configuration", "ConflictView", "GET", _GRANT),
    (_M + "views_configuration", "MentorProfileView", "GET", _GRANT),
    # 1290 sweep: event authority alone does not admit private roster exports; backend/apps/events/mentoring/import_export.py:48-55,69-72
    (_M + "views_completion", "TeamExportView", "GET", _GRANT + (
        ("all", ("view_audit",)), ("refusal_code", ("report_permission_required", "when:manage_events")))),
    (_M + "views_chat_alerts", "MentorAlertRoutesView", "GET", _GRANT),
    ("apps.events.programme.views_insights", "SpaceEventInsightsView", "GET", (("all", ("manage_events",)),)),
    ("apps.integrations.notification_api_channels", "ChannelListView", "GET", _MANAGER),
    ("apps.integrations.notification_api_channels", "ChannelSettingsView", "GET PATCH", _MANAGER),
    ("apps.maintenance.repairs.views_staff", "MyRepairJobsView", "GET", (("standing_only", ()),)),
    ("apps.maintenance.repairs.views_maintenance", "MyMaintenanceView", "GET", (("standing_only", ()),)),
    ("apps.operations.views_requests_hub", "RequestsHubView", "GET", (("standing_only", ()),)),
)
