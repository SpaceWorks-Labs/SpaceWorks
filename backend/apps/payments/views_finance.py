"""Finance ledger screens: income vs spending, and the per-event money view (X55).

Scoped per area through `finance_scope` (#100); 404 while `finance.ledger` is off. The
same numbers export through the report registry (`income-spending`, `finance-*`,
`event-finance`), where the PII export rules apply.
"""

from django.utils.translation import gettext
import csv
from datetime import date, datetime, time, timedelta
from io import StringIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from apps.payments.money_fields import MoneyField
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff
from apps.audit import services as audit
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.local_time import local_now, local_wall_to_utc
from apps.payments.l5_gates import finance_space, space_finance
from apps.payments.ledger_sources import LedgerSession
from apps.payments.money import exponent_ok
from apps.payments.payout_session import full_session, require_full_session, strip_payout_columns
from apps.payments.reports_finance_ledger import EVENT_FIELDS, FIELDS, build_income_spending, event_finance
from apps.payments.serializers_ledger import BROWSER_ONLY
from apps.operations.report_exports import _export_cell

ERRORS = {400: OpenApiResponse(ErrorSerializer), 401: OpenApiResponse(ErrorSerializer),
          403: OpenApiResponse(ErrorSerializer), 404: OpenApiResponse(ErrorSerializer)}
RANGE = [OpenApiParameter("from", OpenApiTypes.DATE, description="First local day (default: 12 months ago)."),
         OpenApiParameter("to", OpenApiTypes.DATE, description="Last local day, inclusive (default: today).")]


class SummaryRowSerializer(serializers.Serializer):
    month = serializers.CharField()
    domain = serializers.CharField()
    machine_type = serializers.CharField(allow_blank=True)
    currency = serializers.CharField()
    income = MoneyField(max_digits=15, decimal_places=3)
    other_income = MoneyField(max_digits=15, decimal_places=3)
    refunds = MoneyField(max_digits=15, decimal_places=3)
    expenses = MoneyField(max_digits=15, decimal_places=3)
    payouts = MoneyField(max_digits=15, decimal_places=3)
    money_in = MoneyField(max_digits=15, decimal_places=3)
    money_out = MoneyField(max_digits=15, decimal_places=3)
    net = MoneyField(max_digits=15, decimal_places=3)


class SummarySerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    rows = SummaryRowSerializer(many=True)
    browser_only_entries = serializers.IntegerField(help_text=BROWSER_ONLY)


class EventFinanceRowSerializer(serializers.Serializer):
    event_id = serializers.IntegerField()
    event = serializers.CharField(allow_blank=True)
    currency = serializers.CharField()
    income = MoneyField(max_digits=15, decimal_places=3)
    refunds = MoneyField(max_digits=15, decimal_places=3)
    other_income = MoneyField(max_digits=15, decimal_places=3)
    expenses = MoneyField(max_digits=15, decimal_places=3)
    payouts = MoneyField(max_digits=15, decimal_places=3)
    spent = MoneyField(max_digits=16, decimal_places=3)
    budget = MoneyField(max_digits=15, decimal_places=3, allow_null=True)
    budget_left = MoneyField(max_digits=15, decimal_places=3, allow_null=True)
    net = MoneyField(max_digits=15, decimal_places=3)


class EventBudgetSerializer(serializers.Serializer):
    currency = serializers.RegexField(r"^[a-z]{3}$")
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=0)

    def validate(self, attrs):
        if not exponent_ok(attrs["amount"], attrs["currency"]):
            raise ValidationError({"detail": gettext("This amount has more decimals than the currency allows."),
                                   "field": "amount"}, code="invalid_amount_precision")
        return attrs


def _range(request, space):
    def parse(name):
        value = request.query_params.get(name)
        try:
            return date.fromisoformat(value) if value else None
        except ValueError:
            raise ValidationError({name: gettext("Use YYYY-MM-DD.")})
    today = local_now(space).date()
    end = parse("to") or today
    start = parse("from")
    if start is None:
        try:
            start = (end.replace(day=1) - timedelta(days=330)).replace(day=1)
        except OverflowError:
            raise ValidationError({"to": gettext("Choose a later end date or enter a start date.")}) from None
    if start > end or (end - start).days > 1100:
        raise ValidationError({"from": gettext("Choose a range of at most three years.")})
    try:
        window_end = local_wall_to_utc(space, datetime.combine(end + timedelta(days=1), time.min))
    except (OverflowError, ValueError):
        raise ValidationError({"to": gettext("Choose an end date on or before 9999-12-30.")}) from None
    try:
        window_start = local_wall_to_utc(space, datetime.combine(start, time.min))
    except (OverflowError, ValueError):
        raise ValidationError({"from": gettext("Choose a later start date.")}) from None
    return start, end, (window_start, window_end)


class FinanceSummaryView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Finance"], summary="Income versus spending by month, area and machine type",
                   description="Every money movement in the caller's finance areas: member charges collected, "
                               "other receipts, refunds, expenses and event payouts. Never mixes currencies. "
                               "Totals leave out money only a browser session sees; `browser_only_entries` counts it.",
                   parameters=RANGE, responses={200: SummarySerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space, _view = finance_space(request, makerspace_id)
        start, end, window = _range(request, space)
        session = LedgerSession(request)
        result = build_income_spending(space.pk, date_range=window, actor=request.user, session=session)
        rows = result.records
        if not full_session(request):
            # Payee money is session-only (#224c): tokens and OAuth clients get no payout figure,
            # nor the money-out/net totals that include it.
            rows = strip_payout_columns(rows)
        return Response({"start": start, "end": end, "rows": rows, "browser_only_entries": session.browser_only})


def _event(space, event_id):
    from apps.events.models import Event

    return get_object_or_404(Event.objects.filter(makerspace=space), pk=event_id)


class EventFinanceView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Finance"], summary="One event's money: income less refunds and spending, against budget",
                   description="Event Manager or finance staff. `format=csv` downloads the same rows.",
                   parameters=[OpenApiParameter("format", OpenApiTypes.STR, enum=["json", "csv"])],
                   responses={200: EventFinanceRowSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id, event_id):
        require_full_session(request)  # the whole row is event payout money (#224c)
        space, view = finance_space(request, makerspace_id)
        if not view.sees("events"):
            raise PermissionDenied(gettext("Events money is for the Event Manager and finance staff."))
        event = _event(space, event_id)
        rows = event_finance(space, None, request.user, event.pk)
        if request.query_params.get("format") == "csv":
            buffer = StringIO()
            writer = csv.DictWriter(buffer, fieldnames=EVENT_FIELDS)
            writer.writeheader()
            # L-M5: an event title like `=HYPERLINK(...)` must reach finance staff as text, never a formula.
            writer.writerows({key: _export_cell(value) for key, value in row.items()} for row in rows)
            response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = f'attachment; filename="event-{event.pk}-money.csv"'
            return response
        for row in rows:
            row["spent"] = row["expenses"] + row["payouts"]
        return Response(EventFinanceRowSerializer(rows, many=True).data)


class EventBudgetView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Finance"], summary="Set an event's finance budget for one currency",
                   description="Event Manager or finance staff. Appends a revision; the newest is the budget. "
                               "Audited `ledger.event_budget_set`. "
                               "403 full_session_required outside an interactive browser session.",
                   request=EventBudgetSerializer, responses={200: EventBudgetSerializer, **ERRORS,
                       400: OpenApiResponse(ErrorSerializer, description="Invalid budget, including `invalid_amount_precision`.")})
    def put(self, request, makerspace_id, event_id):
        require_full_session(request)  # the same session as the event's money it belongs to (#224c)
        from apps.payments.models_event_budget import EventFinanceBudget
        from django.db import transaction
        from apps.makerspaces.folded_capabilities import require_capability_locked
        from apps.tenant_migration.gate_runtime import tenant_write

        space, view = space_finance(request, makerspace_id)  # money of the space, not of a unit (2204, 2242)
        if not view.may_record("events"):
            raise PermissionDenied(gettext("Event budgets are set by the Event Manager or finance staff."))
        event = _event(space, event_id)
        payload = EventBudgetSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        with tenant_write(space.pk), transaction.atomic():
            # fix839: gate re-checked under the makerspace row lock, and the row + its audit commit together.
            require_capability_locked(space, "finance.ledger")
            row = EventFinanceBudget.objects.create(makerspace=space, event=event, event_id_snapshot=event.pk,
                                                    set_by=request.user, **payload.validated_data)
            audit.record(request.user, "ledger.event_budget_set", makerspace=space, target=event,
                         meta={"currency": row.currency, "budget_id": row.pk})
        return Response(EventBudgetSerializer(row).data)


__all__ = ["EventBudgetView", "EventFinanceView", "FIELDS", "FinanceSummaryView"]
