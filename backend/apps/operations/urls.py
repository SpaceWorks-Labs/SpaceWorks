from django.urls import path
from apps.operations.views_report_views import SavedReportViewDetailView, SavedReportViewListCreateView
from apps.operations.views_report_export_jobs import (
    AggregateReportEstimateView, AggregateReportExportJobCreateView, AggregateReportExportJobDetailView,
    AggregateReportExportJobDownloadView, AggregateReportExportJobTicketView, ReportEstimateView,
    ReportExportJobCreateView, ReportExportJobDetailView, ReportExportJobDownloadView, ReportExportJobTicketView,
)

from apps.operations import views
from apps.operations.views_attention import AttentionView
from apps.operations.views_schedule import ScheduleView
from apps.operations.views_requests_hub import RequestsHubView
from apps.operations.views_platform_analytics import PlatformAnalyticsMakerspacesView, PlatformAnalyticsView
from apps.operations.views_platform_overview import PlatformOverviewExportView, PlatformOverviewView
from apps.operations.views_platform_tenant_reports import (
    PlatformTenantAnalyticsView, PlatformTenantCatalogView,
    PlatformTenantDashboardView, PlatformTenantExportView,
    PlatformTenantReportDownloadView, PlatformTenantReportEstimateView, PlatformTenantReportJobDetailView,
    PlatformTenantReportJobView, PlatformTenantReportTicketView,
)
from apps.admin_api.search import StaffSearchView
from apps.operations.views_saved_views import SavedViewDetailView, SavedViewListCreateView
from apps.operations.views_qr_batch_bulk import QrPrintBatchBulkItemsView
from apps.operations.views_stocktake_cancel import StocktakeCancelView, StocktakeLineDeleteView
from apps.operations.views_live import LiveStreamView
from apps.operations.views_metrics import MetricsView
from apps.operations.views_report_schedules import (
    ReportScheduleDetailView,
    ReportScheduleListCreateView,
    ReportScheduleRunNowView,
    ReportScheduleTakeOverView,
)

from .views_stocktake_discipline import StocktakePolicyView, StocktakeScheduleListView, StocktakeScheduleDetailView
from .views_related_facts import BookingRelatedFactsView, EventRelatedFactsView
from .views_area_overview import AreaOverviewView

urlpatterns = [
    # Decision 241: one area list grouped by area / machine type / machine / item category.
    path("admin/makerspace/<int:makerspace_id>/area-overview/<slug:section>", AreaOverviewView.as_view(), name="admin-area-overview"),
    # Decision 216 item 13: read-only side-by-side facts; each section re-checks its own source.
    path("admin/makerspace/<int:makerspace_id>/related-facts/events/<int:event_id>", EventRelatedFactsView.as_view(), name="admin-related-facts-event"),
    path("admin/makerspace/<int:makerspace_id>/related-facts/bookings/<int:booking_id>", BookingRelatedFactsView.as_view(), name="admin-related-facts-booking"),
    path("admin/platform/overview", PlatformOverviewView.as_view(), name="platform-overview"),
    path("admin/platform/overview/export", PlatformOverviewExportView.as_view(), name="platform-overview-export"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/catalog", PlatformTenantCatalogView.as_view(), name="platform-tenant-report-catalog"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/analytics/<slug:report_key>", PlatformTenantAnalyticsView.as_view(), name="platform-tenant-analytics"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/dashboard", PlatformTenantDashboardView.as_view(), name="platform-tenant-dashboard"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export", PlatformTenantExportView.as_view(), name="platform-tenant-report-export"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export/estimate", PlatformTenantReportEstimateView.as_view(), name="platform-tenant-report-estimate"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export/jobs", PlatformTenantReportJobView.as_view(), name="platform-tenant-report-job"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export/jobs/<uuid:job_id>", PlatformTenantReportJobDetailView.as_view(), name="platform-tenant-report-job-detail"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export/jobs/<uuid:job_id>/download", PlatformTenantReportDownloadView.as_view(), name="platform-tenant-report-download"),
    path("admin/platform/analytics/makerspaces/<int:makerspace_id>/reports/<slug:report_key>/export/jobs/<uuid:job_id>/download-ticket", PlatformTenantReportTicketView.as_view(), name="platform-tenant-report-ticket"),
    path("admin/platform/analytics/makerspaces", PlatformAnalyticsMakerspacesView.as_view(), name="platform-analytics-makerspaces"),
    path("admin/platform/analytics/<slug:report_key>", PlatformAnalyticsView.as_view(), name="platform-analytics"),
    path("admin/makerspace/<int:makerspace_id>/stocktake-policy", StocktakePolicyView.as_view(), name="stocktake-policy"),
    path("admin/makerspace/<int:makerspace_id>/stocktake-schedules", StocktakeScheduleListView.as_view(), name="stocktake-schedules"),
    path("admin/makerspace/<int:makerspace_id>/stocktake-schedules/<int:pk>", StocktakeScheduleDetailView.as_view(), name="stocktake-schedule-detail"),
    path("admin/makerspaces/<int:makerspace_id>/saved-report-views", SavedReportViewListCreateView.as_view(), name="saved-report-views"),
    path("admin/makerspaces/<int:makerspace_id>/saved-report-views/<int:pk>", SavedReportViewDetailView.as_view(), name="saved-report-view-detail"),
    path("admin/search", StaffSearchView.as_view(), name="admin-search"),
    path("admin/makerspaces/<int:makerspace_id>/saved-views", SavedViewListCreateView.as_view(), name="admin-saved-views"),
    path("admin/makerspaces/<int:makerspace_id>/saved-views/<int:pk>", SavedViewDetailView.as_view(), name="admin-saved-view-detail"),
    path("admin/makerspaces/<int:makerspace_id>/report-schedules", ReportScheduleListCreateView.as_view(), name="report-schedules"),
    path("admin/report-schedules/<int:pk>", ReportScheduleDetailView.as_view(), name="report-schedule-detail"),
    path("admin/report-schedules/<int:pk>/run-now", ReportScheduleRunNowView.as_view(), name="report-schedule-run-now"),
    path("admin/report-schedules/<int:pk>/take-over", ReportScheduleTakeOverView.as_view(),
         name="report-schedule-take-over"),
    path("health/", views.HealthView.as_view(), name="health"),
    path("health/readiness/", views.ReadinessView.as_view(), name="readiness"),
    path("metrics/", MetricsView.as_view(), name="metrics"),
    path("live/", LiveStreamView.as_view(), name="live"),
    path("admin/makerspace/<int:makerspace_id>/dashboard", views.DashboardView.as_view(), name="operations-dashboard"),
    path("admin/makerspace/<int:makerspace_id>/dashboard/attention", AttentionView.as_view(), name="operations-attention"),  # decision 242
    path("admin/makerspace/<int:makerspace_id>/schedule", ScheduleView.as_view(), name="operations-schedule"),  # decision 242(k)
    path("admin/makerspace/<int:makerspace_id>/requests-hub", RequestsHubView.as_view(), name="operations-requests-hub"),  # DEEP-UX-5
    path("admin/makerspace/<int:makerspace_id>/containers", views.ContainerListCreateView.as_view(), name="containers"),
    path("admin/containers/<int:pk>", views.ContainerDetailView.as_view(), name="container-detail"),
    path("admin/containers/<int:pk>/move", views.ContainerMoveView.as_view(), name="container-move"),
    path("admin/containers/<int:pk>/contents", views.ContainerContentsView.as_view(), name="container-contents"),
    path("admin/containers/<int:pk>/history", views.ContainerHistoryView.as_view(), name="container-history"),
    path("admin/products/<int:pk>/assets/generate", views.AssetGenerateView.as_view(), name="asset-generate"),
    path("admin/assets/<int:pk>/qr", views.AssetQrView.as_view(), name="asset-qr"),
    path("admin/makerspace/<int:makerspace_id>/stock-transfers", views.StockTransferListCreateView.as_view(), name="stock-transfers"),
    path("admin/stock-transfers/<int:pk>", views.StockTransferDetailView.as_view(), name="stock-transfer-detail"),
    path("admin/makerspace/<int:makerspace_id>/stocktakes", views.StocktakeListCreateView.as_view(), name="stocktakes"),
    path("admin/stocktakes/<int:pk>", views.StocktakeDetailView.as_view(), name="stocktake-detail"),
    path("admin/stocktakes/<int:pk>/count-lines", views.StocktakeCountLineView.as_view(), name="stocktake-count-lines"),
    path("admin/stocktakes/<int:pk>/resolve-scan", views.StocktakeResolveScanView.as_view(), name="stocktake-resolve-scan"),
    path("admin/stocktakes/<int:pk>/complete", views.StocktakeCompleteView.as_view(), name="stocktake-complete"),
    path("admin/stocktakes/<int:pk>/approve", views.StocktakeApproveView.as_view(), name="stocktake-approve"),
    path("admin/stocktakes/<int:pk>/apply-adjustments", views.StocktakeApplyAdjustmentsView.as_view(), name="stocktake-apply-adjustments"),
    path("admin/stocktakes/<int:pk>/cancel", StocktakeCancelView.as_view(), name="stocktake-cancel"),
    path("admin/stocktakes/<int:pk>/count-lines/<int:line_id>", StocktakeLineDeleteView.as_view(), name="stocktake-count-line-delete"),
    path("admin/ledger/export", views.AggregateLedgerExportView.as_view(), name="ledger-export-aggregate"),
    path("admin/ledger", views.AggregateLedgerView.as_view(), name="ledger-aggregate"),
    path("admin/analytics/<slug:report_key>", views.AggregateAnalyticsView.as_view(), name="analytics-aggregate"),
    path("admin/reports/catalog", views.AggregateReportCatalogView.as_view(), name="report-catalog-aggregate"),
    path("admin/organizations/<int:organization_id>/analytics/<slug:report_key>", views.OrganizationAnalyticsView.as_view(), name="organization-analytics"),
    path("admin/reports/<slug:report_key>/export", views.AggregateReportExportView.as_view(), name="report-export-aggregate"),
    path("admin/reports/<slug:report_key>/export/estimate", AggregateReportEstimateView.as_view(), name="report-export-estimate-aggregate"),
    path("admin/reports/<slug:report_key>/export/jobs", AggregateReportExportJobCreateView.as_view(), name="report-export-job-aggregate"),
    path("admin/reports/<slug:report_key>/export/jobs/<uuid:job_id>", AggregateReportExportJobDetailView.as_view(), name="report-export-job-detail-aggregate"),
    path("admin/reports/<slug:report_key>/export/jobs/<uuid:job_id>/download", AggregateReportExportJobDownloadView.as_view(), name="report-export-job-download-aggregate"),
    path("admin/reports/<slug:report_key>/export/jobs/<uuid:job_id>/download-ticket", AggregateReportExportJobTicketView.as_view(), name="report-export-job-ticket-aggregate"),
    path("admin/makerspace/<int:makerspace_id>/ledger/export", views.LedgerExportView.as_view(), name="ledger-export"),
    path("admin/makerspace/<int:makerspace_id>/ledger", views.LedgerView.as_view(), name="ledger"),
    path("admin/makerspace/<int:makerspace_id>/accountability", views.AccountabilityReportView.as_view(), name="accountability-dashboard"),
    path("admin/makerspace/<int:makerspace_id>/reports/catalog", views.ReportCatalogView.as_view(), name="report-catalog"),
    path("admin/makerspace/<int:makerspace_id>/problem-reports", views.ProblemReportListView.as_view(), name="problem-report-list"),
    path("admin/makerspace/<int:makerspace_id>/problem-reports/<int:pk>/resolve", views.ProblemReportResolveView.as_view(), name="problem-report-resolve"),
    path("admin/makerspace/<int:makerspace_id>/problem-reports/<int:pk>/triage", views.ProblemReportTriageView.as_view(), name="problem-report-triage"),
    path("admin/makerspace/<int:makerspace_id>/analytics/summary", views.AnalyticsView.as_view(), {"report_key": "summary"}, name="analytics-summary"),
    path("admin/makerspace/<int:makerspace_id>/analytics/taken-items", views.AnalyticsView.as_view(), {"report_key": "taken-items"}, name="analytics-taken-items"),
    path("admin/makerspace/<int:makerspace_id>/analytics/active-loans", views.AnalyticsView.as_view(), {"report_key": "active-loans"}, name="analytics-active-loans"),
    path("admin/makerspace/<int:makerspace_id>/analytics/returns", views.AnalyticsView.as_view(), {"report_key": "returns"}, name="analytics-returns"),
    path("admin/makerspace/<int:makerspace_id>/analytics/damaged-missing", views.AnalyticsView.as_view(), {"report_key": "damaged-missing"}, name="analytics-damaged-missing"),
    path("admin/makerspace/<int:makerspace_id>/analytics/damaged-lost", views.AnalyticsView.as_view(), {"report_key": "damaged-lost"}, name="analytics-damaged-lost"),
    path("admin/makerspace/<int:makerspace_id>/analytics/qr-scans", views.AnalyticsView.as_view(), {"report_key": "qr-scans"}, name="analytics-qr-scans"),
    path("admin/makerspace/<int:makerspace_id>/analytics/most-lent", views.AnalyticsView.as_view(), {"report_key": "most-lent"}, name="analytics-most-lent"),
    path("admin/makerspace/<int:makerspace_id>/analytics/top-borrowers", views.AnalyticsView.as_view(), {"report_key": "top-borrowers"}, name="analytics-top-borrowers"),
    path("admin/makerspace/<int:makerspace_id>/analytics/recently-added", views.AnalyticsView.as_view(), {"report_key": "recently-added"}, name="analytics-recently-added"),
    path("admin/makerspace/<int:makerspace_id>/analytics/machine-usage", views.AnalyticsView.as_view(), {"report_key": "machine-usage"}, name="analytics-machine-usage"),
    path("admin/makerspace/<int:makerspace_id>/analytics/event-attendance", views.AnalyticsView.as_view(), {"report_key": "event-attendance"}, name="analytics-event-attendance"),
    path("admin/makerspace/<int:makerspace_id>/analytics/booking-utilization", views.AnalyticsView.as_view(), {"report_key": "booking-utilization"}, name="analytics-booking-utilization"),
    path("admin/makerspace/<int:makerspace_id>/analytics/maintenance-activity", views.AnalyticsView.as_view(), {"report_key": "maintenance-activity"}, name="analytics-maintenance-activity"),
    path("admin/makerspace/<int:makerspace_id>/analytics/member-activity", views.AnalyticsView.as_view(), {"report_key": "member-activity"}, name="analytics-member-activity"),
    path("admin/makerspace/<int:makerspace_id>/analytics/fablab-health", views.AnalyticsView.as_view(), {"report_key": "fablab-health"}, name="analytics-fablab-health"),
    path("admin/makerspace/<int:makerspace_id>/analytics/payment-reconciliation", views.AnalyticsView.as_view(), {"report_key": "payment-reconciliation"}, name="analytics-payment-reconciliation"),
    path("admin/makerspace/<int:makerspace_id>/analytics/<slug:report_key>", views.AnalyticsView.as_view(), name="analytics-generic"),
    path("admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export", views.ReportExportView.as_view(), name="report-export"),
    path("admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export/estimate", ReportEstimateView.as_view(), name="report-export-estimate"),
    path("admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export/jobs", ReportExportJobCreateView.as_view(), name="report-export-job"),
    path("admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export/jobs/<uuid:job_id>", ReportExportJobDetailView.as_view(), name="report-export-job-detail"),
    path("admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export/jobs/<uuid:job_id>/download", ReportExportJobDownloadView.as_view(), name="report-export-job-download"),
    path("admin/makerspace/<int:makerspace_id>/reports/<slug:report_key>/export/jobs/<uuid:job_id>/download-ticket", ReportExportJobTicketView.as_view(), name="report-export-job-ticket"),
    path("admin/makerspace/<int:makerspace_id>/qr-print-batches", views.QrPrintBatchListCreateView.as_view(), name="qr-print-batches"),
    path("admin/qr-print-batches/<int:pk>", views.QrPrintBatchDetailView.as_view(), name="qr-print-batch-detail"),
    path("admin/qr-print-batches/<int:pk>/items", views.QrPrintBatchItemView.as_view(), name="qr-print-batch-items"),
    path("admin/qr-print-batches/<int:pk>/items/bulk", QrPrintBatchBulkItemsView.as_view(), name="qr-print-batch-items-bulk"),
    path("admin/qr-print-batches/<int:pk>/download", views.QrPrintBatchDownloadView.as_view(), name="qr-print-batch-download"),
]
