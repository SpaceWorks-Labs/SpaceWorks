from django.utils import timezone
from django.utils.translation import gettext
from django.db.models import Count, IntegerField, OuterRef, Q, Subquery
from drf_spectacular.utils import OpenApiResponse, OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework import serializers, status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.native_session import is_native_session
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.payments import stripe_client
from apps.payments.member_access import (
    member_may_see_own_charges,
    member_payment_actor,
    member_payment_memberships,
)
from apps.payments.availability import online_payments_enabled_for
from apps.payments.member_scope import member_payment_queryset
from apps.payments.models import Payment
from apps.payments.serializers import (
    ArchivedPaymentSummarySerializer,
    CheckoutUrlSerializer,
    MemberPaymentSerializer,
)
from apps.payments.services import PaymentRailConflict, create_checkout_url
from apps.payments.subjects import resolve_subject_labels
from apps.payments.reconciliation import with_refunds
from apps.payments.due_dates import due_condition, order_by_due
from apps.payments.serializers_reconciliation import PaymentListFilterSerializer
from apps.payments.schemas_billing import PAYMENT_FILTER_ERROR


class ArchivedPaymentDiscoveryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        summary="Discover the caller's archived makerspace payments",
        description=(
            "Lists archived makerspaces where the caller is or was a member and has payment "
            "history available to read or settle."
        ),
        request=None,
        responses={
            200: ArchivedPaymentSummarySerializer(many=True),
            401: OpenApiResponse(ErrorSerializer),
        },
    )
    def get(self, request):
        from apps.accounts.staff_identity import actor_ids_for
        from apps.payments.outstanding import uncollectable_ids

        dead = uncollectable_ids(Payment.objects.filter(member_id__in=actor_ids_for(request.user)))
        payment_counts = (
            member_payment_queryset(request.user, OuterRef("makerspace_id"))
            .order_by()
            .values("member_id")
            .annotate(
                pending_count=Count(
                    "id", filter=Q(status=Payment.Status.PENDING) & ~Q(pk__in=dead)
                ),
                total_count=Count("id"),
            )
        )
        memberships = (
            member_payment_memberships(request.user)
            .filter(makerspace__archived_at__isnull=False)
            .annotate(
                pending_count=Subquery(
                    payment_counts.values("pending_count")[:1],
                    output_field=IntegerField(),
                ),
                total_count=Subquery(
                    payment_counts.values("total_count")[:1],
                    output_field=IntegerField(),
                ),
            )
            .filter(total_count__gt=0)
            .order_by("makerspace__name", "makerspace_id")
            .values(
                "makerspace_id",
                "makerspace__slug",
                "makerspace__name",
                "pending_count",
                "total_count",
            )
        )
        rows = [
            {
                "makerspace": {
                    "id": row["makerspace_id"],
                    "slug": row["makerspace__slug"],
                    "name": row["makerspace__name"],
                },
                "pending_count": row["pending_count"],
                "total_count": row["total_count"],
            }
            for row in memberships
        ]
        return Response(ArchivedPaymentSummarySerializer(rows, many=True).data)


class MemberPaymentPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = MemberPaymentSerializer(many=True)


class MemberPaymentPagination(PageNumberPagination):
    page_size = 24


def _filter_member_due(queryset, state):
    from apps.makerspaces.models import Makerspace

    now = timezone.now()
    owners = Makerspace.objects.filter(pk__in=queryset.order_by().values("makerspace_id")).only("timezone")
    conditions = Q(pk__in=[])
    for owner in owners:
        conditions |= Q(makerspace_id=owner.pk) & due_condition(owner, state, now=now)
    return queryset.filter(conditions, status=Payment.Status.PENDING)


class MemberPaymentHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=["Payments"],
        summary="List the caller's payment history",
        description=(
            "Active members, former members (also removed ones) and account-only charge owners may "
            "read their own history. A former member gets their own charges only. The pending charge "
            "of a new application is listed while that application is approved and open. "
            "Supply page=1 for a 24-row page. Omitting page returns the legacy array."
        ),
        parameters=[OpenApiParameter("due_state", str, enum=["overdue", "due_today", "upcoming"]),
                    OpenApiParameter("page", int)],
        request=None,
        responses={
            200: PolymorphicProxySerializer(component_name="MemberPaymentHistory",
                                            serializers=[MemberPaymentPageSerializer, MemberPaymentSerializer(many=True)],
                                            resource_type_field_name=None, many=False),
            400: OpenApiResponse(PAYMENT_FILTER_ERROR),
            401: OpenApiResponse(ErrorSerializer, description="Authentication required."),
            403: OpenApiResponse(ErrorSerializer, description="No active membership and no own charge here."),
            404: OpenApiResponse(ErrorSerializer, description="Requested page does not exist."),
        },
    )
    def get(self, request, makerspace_id):
        if not member_may_see_own_charges(request.user, makerspace_id):
            return Response(
                {"detail": gettext("An active membership or an existing charge is required."), "code": "permission_denied"},
                status=403,
            )
        filters = PaymentListFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        queryset = member_payment_queryset(request.user, makerspace_id)
        # Collaborative charges use their OWNING space's local day, not this page's zone.
        state = filters.validated_data.get("due_state")
        if state:
            queryset = _filter_member_due(queryset, state)
        queryset = order_by_due(with_refunds(queryset.select_related("makerspace")))
        queryset = queryset.prefetch_related("refund_cases", "capture_flags")
        pager = MemberPaymentPagination() if "page" in request.query_params else None
        rows = pager.paginate_queryset(queryset, request) if pager else list(queryset)
        data = MemberPaymentSerializer(rows, many=True, context={
            "native_session": is_native_session(request.user),
            "payment_subject_labels": resolve_subject_labels(rows),
            **_member_payment_context(rows, request.user),
            # They see and pay old charges (decision 2382); asking for a refund is a member's step.
            "former_member": member_payment_memberships(request.user).filter(
                makerspace_id=makerspace_id).exclude(status="active").exists(),
        }).data
        return pager.get_paginated_response(data) if pager else Response(data)


def _member_payment_context(rows, viewer=None):
    """Rail availability and receipts for a page of charges, resolved in bulk.

    Both are per-row questions with per-makerspace answers, so asking them inside the
    serializer would re-read settings, credentials and the settlement table once per
    charge. Every row in one member list belongs to one space, so the rail resolves once.
    """
    from apps.payments.checkout_subject import cancelled_pending_payment_ids
    from apps.payments.models import ManualSettlement
    from apps.payments.outstanding import uncollectable_ids

    from apps.payments.payment_rows_l5 import member_offline_context

    if not rows:
        return {"payment_rails": {}, "payment_settlements": {}, "payment_offline": member_offline_context([], viewer)}
    receipts = ManualSettlement.effective_for_many(rows)
    # Keyed by OWNING makerspace, not answered once for the page. A collaborative-event
    # charge is owned by the host space and merely routed here through `via_makerspace`,
    # and that host has its own modules, features and credentials -- so one scalar taken
    # from the first row would hide a valid checkout, or advertise an impossible one, for
    # every charge belonging to a different owner. Resolved once per distinct owner, so
    # a page of charges from one space still costs one lookup.
    rails = {}
    for row in rows:
        if (row.makerspace_id, row.subject_type) not in rails:
            rails[(row.makerspace_id, row.subject_type)] = online_payments_enabled_for(row)
    return {
        "payment_rails": rails, "payment_settlements": receipts,
        "payment_offline": member_offline_context(rows, viewer),
        "cancelled_pending_payment_ids": cancelled_pending_payment_ids(rows),
        "uncollectable_payment_ids": uncollectable_ids(Payment.objects.filter(pk__in=[row.pk for row in rows])),
    }
