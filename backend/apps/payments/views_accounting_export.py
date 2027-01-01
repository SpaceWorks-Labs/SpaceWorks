"""Accounting journal export (lane COMP-5): a balanced CSV for the space's bookkeeper.

`view_finance` only (a Space Manager has it): an area manager sees their own area's money in
the finance screens, but the whole-space journal is a finance-staff document. Answers 404
while the space's `finance.ledger` switch is off, like every finance screen. The CSV
download is audited; the JSON preview returns totals and a few lines and is not.
"""

from datetime import timedelta

from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.exports import csv_response
from apps.admin_api.permissions import IsActiveStaff
from apps.audit import services as audit
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.payments import accounting_export as journal
from apps.payments.l5_gates import action_space
from apps.payments.payout_session import require_full_session
from apps.payments.unit_payer_scope import payer_user_ids

PREVIEW_LINES = 20
ERRORS = {400: OpenApiResponse(ErrorSerializer), 401: OpenApiResponse(ErrorSerializer),
          403: OpenApiResponse(ErrorSerializer), 404: OpenApiResponse(ErrorSerializer)}


class JournalQuerySerializer(serializers.Serializer):
    date_from = serializers.DateField(source="from")
    date_to = serializers.DateField(source="to")
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False, allow_blank=True)
    output = serializers.ChoiceField(choices=["preview", "csv"], required=False, default="preview")

    def validate(self, attrs):
        first, last = attrs["from"], attrs["to"]
        if last < first:
            raise serializers.ValidationError({"date_to": gettext("The end date is before the start date.")})
        if last - first > timedelta(days=journal.MAX_DAYS - 1):
            raise serializers.ValidationError(
                {"date_to": gettext("Export at most %(days)d days at a time.") % {"days": journal.MAX_DAYS}})
        return attrs


class JournalLineSerializer(serializers.Serializer):
    class Meta:
        ref_name = "AccountingJournalLine"  # the finance report owns "JournalLine"

    date = serializers.DateField()
    account = serializers.CharField()
    debit = serializers.CharField()
    credit = serializers.CharField()
    memo = serializers.CharField()
    reference = serializers.CharField()
    currency = serializers.CharField()


class JournalPreviewSerializer(serializers.Serializer):
    line_count = serializers.IntegerField()
    totals = serializers.DictField(child=serializers.DictField(child=serializers.CharField()),
                                   help_text="Per currency: total debit and total credit (always equal).")
    preview = JournalLineSerializer(many=True)


class AccountingJournalExportView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Finance"], summary="Accounting journal for a date range (preview or CSV)",
        description="Settled member charges, refunds, finance-ledger receipts and expenses and event payouts as a "
                    "balanced two-line-per-movement journal. Columns: date, account, debit, credit, memo, reference, "
                    "currency. Account codes come from the space's billing `account_codes`. Needs `view_finance` and an interactive session; "
                    "404 while `finance.ledger` is off. `output=csv` downloads the file and is audited "
                    "`accounting.journal_exported`.",
        parameters=[OpenApiParameter("date_from", OpenApiTypes.DATE, required=True),
                    OpenApiParameter("date_to", OpenApiTypes.DATE, required=True,
                                     description=f"Inclusive; at most {journal.MAX_DAYS} days after date_from."),
                    OpenApiParameter("currency", OpenApiTypes.STR, description="Three-letter code; default all."),
                    OpenApiParameter("output", OpenApiTypes.STR, enum=["preview", "csv"])],
        responses={200: OpenApiResponse(JournalPreviewSerializer, description="`output=preview`; `output=csv` "
                                        "returns `text/csv` instead."), **ERRORS})
    def get(self, request, makerspace_id):
        require_full_session(request)  # #224c/226g: a device or token is refused before it learns a switch or a role
        space = action_space(request, makerspace_id, rbac.Action.VIEW_FINANCE, feature="finance.ledger")
        query = JournalQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        try:
            journal.date_window(space, data["from"], data["to"])
        except OverflowError as exc:
            raise serializers.ValidationError({
                "detail": gettext("Enter a valid date."),
                "code": "journal_date_range_invalid",
            }) from exc
        currency = (data.get("currency") or "").lower()
        lines = journal.build_journal(space, data["from"], data["to"], currency or None,
                                      payer_ids=payer_user_ids(request.user, space.pk, rbac.Action.VIEW_FINANCE))
        if data["output"] == "csv":
            from django.db import transaction
            from apps.core.lock_order import lock_makerspaces

            with transaction.atomic():
                lock_makerspaces((space.pk,), role="write")
                audit.record(request.user, "accounting.journal_exported", makerspace=space, target=space,
                             meta={"date_from": data["from"].isoformat(), "date_to": data["to"].isoformat(),
                                   "currency": currency, "line_count": len(lines)})
            name = f"journal-{space.pk}-{data['from']}-{data['to']}.csv"
            return csv_response([journal.FIELDS, *(line.as_row() for line in lines)], name)
        rows = [dict(zip(journal.FIELDS, line.as_row())) for line in lines[:PREVIEW_LINES]]
        return Response({"line_count": len(lines), "totals": journal.totals(lines), "preview": rows})
