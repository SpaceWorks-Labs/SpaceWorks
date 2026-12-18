"""Explicit platform read surface over the canonical tenant report handlers.

No tenant session is minted: each handler retains its report/action/module checks.
The platform surface refuses unservable tenants before any data is read.
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view

from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from .platform_scope import _platform_context_for_view
from .views_dashboard_api import DashboardView
from .views_report_export_jobs import (
    ReportEstimateView, ReportExportJobCreateView, ReportExportJobDetailView,
    ReportExportJobDownloadView, ReportExportJobTicketView,
)
from .views_reports import AnalyticsView, ReportCatalogView, ReportExportView
from apps.constants import PRIVATE_NO_STORE


class PlatformTenantReadMixin:
    permission_classes = [IsActiveSuperAdmin]
    http_method_names = ["get", "head", "options"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        _platform_context_for_view(request)  # Also refuses native authority.
        get_object_or_404(
            servable_queryset(Makerspace.objects.all()),
            pk=kwargs["makerspace_id"],
        )

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response


@extend_schema(tags=["Platform tenant reports"], description="Platform browser read only. Unservable tenants are refused; the canonical tenant report RBAC and module checks apply.")
class PlatformTenantCatalogView(PlatformTenantReadMixin, ReportCatalogView):
    pass


@extend_schema(tags=["Platform tenant reports"], description="Platform browser read only. Unservable tenants are refused; the canonical tenant report RBAC and module checks apply.")
class PlatformTenantAnalyticsView(PlatformTenantReadMixin, AnalyticsView):
    pass


@extend_schema(tags=["Platform tenant reports"], description="Platform browser read only. Unservable tenants are refused; the canonical dashboard action checks apply.")
class PlatformTenantDashboardView(PlatformTenantReadMixin, DashboardView):
    pass


@extend_schema(tags=["Platform tenant reports"], description="Platform browser export only. Unservable tenants are refused; the canonical export RBAC, module checks and render throttle apply.")
class PlatformTenantExportView(PlatformTenantReadMixin, ReportExportView):
    pass


class PlatformTenantReportEstimateView(PlatformTenantReadMixin, ReportEstimateView):
    pass


@extend_schema_view(get=extend_schema(operation_id="api_v1_admin_platform_analytics_makerspaces_reports_export_jobs_list"))
class PlatformTenantReportJobView(PlatformTenantReadMixin, ReportExportJobCreateView):
    http_method_names = ["get", "head", "options", "post"]


class PlatformTenantReportJobDetailView(PlatformTenantReadMixin, ReportExportJobDetailView):
    pass


class PlatformTenantReportDownloadView(PlatformTenantReadMixin, ReportExportJobDownloadView):
    http_method_names = ["get", "head", "options", "post"]


class PlatformTenantReportTicketView(PlatformTenantReadMixin, ReportExportJobTicketView):
    http_method_names = ["options", "post"]
