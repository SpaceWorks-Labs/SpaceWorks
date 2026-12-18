"""Request parsing shared by the report preview, export and organization views.

Split out of ``views_reports`` (phase 10) so the views stay under the file ceiling; the
names are re-exported there, where existing callers import them.
"""

from datetime import date, timedelta

from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.operations.serializers_reports_audit import AuditReportFilterSerializer
from apps.operations.serializers_reports_payments import PaymentReportFilterSerializer
from apps.payments.models import Payment


HOURLY_REPORTS = {"booking-occupancy", "presence-activity-hours", "audit-activity-hours"}


def validate_report_dates(start, end, report_key=None):
    if start is None or end is None:
        return
    days = (end - start).days
    if report_key in HOURLY_REPORTS:
        too_wide = days >= 400
        message = gettext("Choose a report window of at most 400 days.")
    else:
        anniversary = (start.replace(year=start.year + 3, day=28 if start.month == 2 and start.day == 29 else start.day)
                       if start.year <= date.max.year - 3 else date.max)
        too_wide = end >= anniversary and start.year <= date.max.year - 3
        message = gettext("Choose a report window of at most three years.")
    if too_wide:
        raise ValidationError({"code": "report_window_too_wide", "detail": message})


def validate_report_window(window, report_key=None):
    from .report_date_ranges import range_days
    start, end = range_days(window)
    validate_report_dates(start, end - timedelta(days=1) if end else None, report_key)


class RetentionFilterSerializer(serializers.Serializer):
    months = serializers.IntegerField(required=False, min_value=1, max_value=120)


SUBJECT_REPORT_DESCRIPTION = (
    "Subject reports require live resource management plus tenant VIEW_AUDIT. "
    "For bookable_space use booking-resource-utilization, booking-reservations or booking-answers; "
    "bookings.analytics / bookings.exports must be enabled. Resource PDF requires tenant MANAGE_BOOKINGS, "
    "bookings.utilization_pdf and complete start/end dates. Dates are tenant-local, end inclusive; "
    "reservation detail includes overlapping windows. No credentials are exported. "
    "Event PDFs require full event management and an ended event. Subjects cannot be scheduled or aggregated. "
    "Active-loan and return detail rows include count=1 for chart summaries of returned rows. "
    "Event, booking and audit detail exports retain their explicit column allowlists and use table specs. "
    "FabLab health rows include makerspace_id in tenant previews."
)


DATE_RANGE_PARAMETERS = [
    OpenApiParameter("start", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("end", OpenApiTypes.DATE, OpenApiParameter.QUERY),
]
RETENTION_PARAMETERS = [OpenApiParameter("months", OpenApiTypes.INT, OpenApiParameter.QUERY, description="Retention anniversary in months (1-120); default 3, 6 and 12.")]
PAYMENT_FILTER_PARAMETERS = [
    OpenApiParameter("status", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=Payment.Status.values),
    OpenApiParameter("subject_type", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=Payment.SubjectType.values),
]
PREVIEW_PARAMETERS = [
    OpenApiParameter("subject_kind", OpenApiTypes.STR, OpenApiParameter.QUERY, description="Typed tenant-local subject (event or bookable_space), paired with subject_id. Booking resources require manage_reservations plus tenant VIEW_AUDIT; resource PDF requires tenant MANAGE_BOOKINGS and both dates. Subject filters cannot be scheduled or aggregated."),
    OpenApiParameter("subject_id", OpenApiTypes.INT, OpenApiParameter.QUERY),
    OpenApiParameter("limit", OpenApiTypes.INT, OpenApiParameter.QUERY),
    *DATE_RANGE_PARAMETERS,
    *PAYMENT_FILTER_PARAMETERS,
    *RETENTION_PARAMETERS,
    OpenApiParameter("grain", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=["day", "week", "month"]),
]


def _export_format(request, definition=None):
    fmt = (request.query_params.get("format") or "csv").strip().lower()
    allowed = definition.allowed_formats if definition is not None else ("csv", "xlsx")
    if fmt not in allowed:
        raise ValidationError({"format": gettext('Use {value}.').format(value=' or '.join(allowed))})
    return fmt


FILTER_SERIALIZERS = {
    "member-retention": RetentionFilterSerializer,
    "payments-ledger": PaymentReportFilterSerializer,
    "revenue-over-time": PaymentReportFilterSerializer,
    "cash-book": PaymentReportFilterSerializer,
    "accounting-journal": PaymentReportFilterSerializer,
    "payment-reconciliation": PaymentReportFilterSerializer,
    "audit-trail": AuditReportFilterSerializer,
}


def _report_filters(request, report_key):
    from .report_subjects import SubjectFilterSerializer, SUBJECTS
    subjects = SubjectFilterSerializer(data=request.query_params)
    subjects.is_valid(raise_exception=True)
    values = dict(subjects.validated_data)
    if values and not any(report_key in adapter.report_keys for adapter in SUBJECTS.values()):
        raise ValidationError({"subject_kind": gettext("Unsupported subject for this report.")})
    serializer_class = FILTER_SERIALIZERS.get(report_key)
    if serializer_class is None:
        return values
    serializer = serializer_class(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return {**serializer.validated_data, **values}


def _grain_param(request, definition):
    value = (request.query_params.get("grain") or (definition.grains or ("day",))[0]).strip().lower()
    allowed = definition.grains or ("day",)
    if value not in allowed:
        raise ValidationError({"grain": gettext('Use one of: {value}.').format(value=', '.join(allowed))})
    return value
