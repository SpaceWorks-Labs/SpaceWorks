"""R4 shard 01: id_programmes (host-space actions through `access.programme_for/card_for`, 593(1) fixed there)."""
_VIEW = (("all", ("view_id_programmes",)),)
_MANAGE = _VIEW + (("all", ("manage_id_programmes",)),)
_M = "apps.id_programmes."

ROWS = (
    # Organisation list: no VIEW on any space is 403 (gate added in OrganizationProgrammeListView.get).
    (_M + "views", "OrganizationProgrammeListView", "GET", (("filter", ("view_id_programmes",)),)),
    # Create: has_standing (404) then can(MANAGE) (403) before the capability guard.
    (_M + "views", "OrganizationProgrammeListView", "POST", (("all", ("manage_id_programmes",)),)),
    (_M + "views", "ProgrammeDetailView", "GET", _VIEW),
    (_M + "views", "ProgrammeDetailView", "PATCH DELETE", _MANAGE),
    (_M + "views", "ProgrammeDesignView", "GET", _MANAGE),
    (_M + "views", "ProgrammeApprovalView", "GET PUT", _MANAGE),
    (_M + "views_archive", "ProgrammeArchiveView", "POST", _MANAGE),
    (_M + "views_archive", "ProgrammeUnarchiveView", "POST", _MANAGE),
    (_M + "views_preview", "ProgrammeSheetPreviewView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeCardListView", "GET", _VIEW),
    (_M + "views_cards", "ProgrammeCardListView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeCardDetailView", "GET", _VIEW),
    (_M + "views_cards", "ProgrammeCardDetailView", "PATCH DELETE", _MANAGE),
    (_M + "views_cards", "ProgrammeCardDownloadView", "GET", _MANAGE),
    (_M + "views_cards", "ProgrammeCardEmailView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeCardPhotoRequestView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeCardJobView", "GET", _VIEW),
    (_M + "views_cards", "ProgrammeCardJobView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeDecisionView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeImportPreviewView", "POST", _MANAGE),
    (_M + "views_cards", "ProgrammeImportView", "POST", _MANAGE),
)
