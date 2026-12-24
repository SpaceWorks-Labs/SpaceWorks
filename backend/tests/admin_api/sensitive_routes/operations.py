"""Staff routes of `operations` that return money, personal details or a stored file (see the package)."""

ROWS = {
    "operations.views_area_overview.AreaOverviewView.get": "money | unit",
    "operations.views_dashboard_api.DashboardView.get": "money,person | unit",
    "operations.views_ledger.LedgerExportView.get": "money,file | unit,window",
    "operations.views_ledger.LedgerView.get": "money | unit,window",
    "operations.views_org_reports.OrganizationAnalyticsView.get": "money | permission",
    "operations.views_problem_reports.ProblemReportListView.get": "person | permission",
    "operations.views_problem_reports.ProblemReportResolveView.post": "money,person | permission",
    "operations.views_problem_reports.ProblemReportTriageView.post": "money,person | permission",
    "operations.views_qr_batches.AssetGenerateView.post": "money | permission",
    "operations.views_report_export_jobs.ReportExportJobCreateView.post": "file | unit,window",
    "operations.views_report_export_jobs.ReportExportJobDownloadView.get": "file | unit,window",
    "operations.views_report_export_jobs.ReportExportJobDownloadView.post": "file | unit,window",
    "operations.views_report_export_jobs.ReportExportJobTicketView.post": "file | unit,window",
    "operations.views_report_schedules.ReportScheduleDetailView.delete": "money,file | unit",
    "operations.views_report_schedules.ReportScheduleDetailView.patch": (
        "money,person | unit,window", "asks for the personal-data window: may change the report or its recipients"),
    "operations.views_report_schedules.ReportScheduleListCreateView": (
        "money,person | unit,window", "asks for the personal-data window: files with names are mailed out later"),
    "operations.views_report_schedules.ReportScheduleRunNowView.post": (
        "money,file | unit,window", "asks for the personal-data window: builds a file with names at once"),
    "operations.views_reports.ReportCatalogView.get": "money | unit",
    "operations.views_reports.ReportExportView.get": "money,file | unit,window",
    "operations.views_requests_hub.RequestsHubView.get": "money,person | window",
    "operations.views_saved_views.SavedViewDetailView.get": "person | permission",
    "operations.views_saved_views.SavedViewDetailView.patch": "person | permission",
    "operations.views_saved_views.SavedViewListCreateView.get": "person | permission",
    "operations.views_saved_views.SavedViewListCreateView.post": "person | permission",
    "operations.views_stocktake.StocktakeApplyAdjustmentsView.post": "money | permission",
}
