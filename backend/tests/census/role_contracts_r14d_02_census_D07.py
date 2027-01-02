"""R14 lane D shard 02 (D07-R14D): operations (saved views, saved report views, report schedules), read from the handlers.

* Staff-list saved views (`operations/views_saved_views.py`): the list and create gate is `require_entity` over
  `ENTITY_ACTIONS[entity]`; the census drives `entity=members` (manage_members: query fact for the GET, body fact for the POST,
  `d07_route_inputs_r14d`). A detail route is OWNER FIRST: `accessible_views` is own rows plus shared rows, so a private view
  of someone else is a flat 404 before any entity gate (`get_object_or_404`), for every staff role.
* Saved report views (`views_report_views.py`): `space_for_views` -> `_makerspace_for_catalog` (the union of every report
  action, a counter-only role refused 403 by `refuse_handout_only`) -> module reports -> feature `reports.saved_views`. The list
  is narrowed to the caller's own and shared rows (a stranger reads an empty page); a detail row is the owner's (a stranger that
  passed the catalogue gate gets 404); the create authorizes the state's report (`taken-items`: view_audit).
* Report schedules (`views_report_schedules.py`): the list and create gate is the same catalogue; the list is narrowed to what
  `report_schedule_reach.manageable` shows (the creator's, or every one of a space the actor manages), so a stranger reads an
  empty page; the create also needs the chosen report's action (`taken-items`: view_audit). A detail / run-now route resolves
  through `_scoped_schedule` -> `manageable` and answers a flat 404 to everyone but the creator or the Space Manager.
  docs/INVARIANTS.md decides that 404: "A schedule is listed, edited, deleted and run only by its creator or the space's Space
  Manager (`operations/report_schedule_reach.py`, else 404)" (section of the report schedules, checked verbatim by
  `test_owned_citations_r14d_census_D07.py`).
"""
from tests.census.role_contracts_r13_01_census_D07 import REPORT_ACTIONS

_O = "apps.operations."
MEMBERS = (("all", ("manage_members",)),)
CATALOGUE = ("any_of", "refuse_handout", *REPORT_ACTIONS)
CATALOGUE_CREATE = (("any_except", (*REPORT_ACTIONS, "refuse_handout_only")), ("all", ("view_audit",)))
OWN_VIEW = (("owned", ("owner_first", "manage_members")),)
OWN_SCHEDULE = (("owned", ("owner_first", "view_audit")),)

ROWS = (
    (_O + "views_saved_views", "SavedViewListCreateView", "GET POST", MEMBERS),
    (_O + "views_saved_views", "SavedViewDetailView", "GET PATCH DELETE", OWN_VIEW),
    (_O + "views_report_views", "SavedReportViewListCreateView", "GET", (("owned", (*CATALOGUE, "empty_others")),)),
    (_O + "views_report_views", "SavedReportViewListCreateView", "POST", CATALOGUE_CREATE),
    (_O + "views_report_views", "SavedReportViewDetailView", "GET PATCH DELETE", (("owned", CATALOGUE),)),
    (_O + "views_report_schedules", "ReportScheduleListCreateView", "GET", (("owned", (*CATALOGUE, "empty_others")),)),
    (_O + "views_report_schedules", "ReportScheduleListCreateView", "POST", CATALOGUE_CREATE),
    (_O + "views_report_schedules", "ReportScheduleDetailView", "PATCH DELETE", OWN_SCHEDULE),
    (_O + "views_report_schedules", "ReportScheduleRunNowView", "POST", OWN_SCHEDULE),
)
