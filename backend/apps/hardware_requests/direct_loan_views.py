from django.db.models import Prefetch, Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.core.ascii_int import ascii_int
from apps.accounts import rbac
from apps.accounts.models import User
from apps.accounts.pii_presentation import pii_visible
from apps.hardware_requests.lending_privacy import private_refusals
from apps.hardware_requests import direct_loan_workflow
from apps.hardware_requests.direct_loan_member_rows import _MembersThenGuests
from apps.hardware_requests.direct_loan_self_checkout_scope import returnable_self_checkout_loan
from apps.hardware_requests.direct_loan_serializers import (
    DirectLoanIssueSerializer, DirectLoanMemberSerializer, DirectLoanReturnSerializer, DirectLoanSerializer,
)
from apps.hardware_requests.models import HardwareRequestItem, PublicToolLoan
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, RETURN_IDEMPOTENCY_HEADER
from apps.hardware_requests.permissions import (CanIssueDirectLoan, CanListOrIssueDirectLoan, CanReturnDirectLoan,
                                               scope_direct_loan_list)
from apps.hardware_requests.view_helpers import ACTION_ERROR_RESPONSES, ERROR_503
from apps.makerspaces.guards import require_feature
from apps.makerspaces.models import Makerspace, MakerspaceMembership
from apps.makerspaces.origin_scope import origin_scoped_makerspace_id
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.walk_in_matching import phone_contains, phone_q, search_digits


class DirectLoanListCreateView(generics.ListAPIView):
    permission_classes = [CanListOrIssueDirectLoan]
    serializer_class = DirectLoanSerializer

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        queryset = PublicToolLoan.objects.select_related(
            "container", "request", "request__issued_by", "requester"
        ).prefetch_related(
            Prefetch(
                "request__items",
                queryset=HardwareRequestItem.objects.select_related("product").order_by("product__name"),
            )
        ).filter(makerspace_id=makerspace_id, source=PublicToolLoan.Source.ADMIN_DIRECT)
        queryset = scope_direct_loan_list(self.request.user, makerspace_id, queryset)
        status_filter = self.request.query_params.get("status")
        if status_filter:
            queryset = queryset.filter(status=status_filter)
        if self.request.query_params.get("overdue") == "true":  # decision 242: IN4
            queryset = queryset.filter(returned_at__isnull=True, due_at__lt=timezone.now())
        if term := (self.request.query_params.get("search") or "").strip():
            match = Q(requester__username__icontains=term)
            if pii_visible(self.request.user, makerspace_id):
                match |= Q(requester__first_name__icontains=term) | Q(requester__last_name__icontains=term) | Q(requester__email__icontains=term)
            queryset = queryset.filter(match)
        return queryset.order_by("-checked_out_at", "-pk")

    @extend_schema(
        tags=["Admin requests"],
        summary="List direct handout loans",
        parameters=[OpenApiParameter("status", str, required=False), OpenApiParameter("overdue", bool, required=False),
                    OpenApiParameter("search", str, required=False,
                                     description="Borrower name, username or email (decision 242)."),
                    OpenApiParameter("id", int, required=False,
                                     description="Only this handout, for a stable per-loan link (UX-PRO-FIX-2). It may "
                                                 "also name a checked-out self-checkout loan the caller can return "
                                                 "(decision 2177).")],
        responses={200: DirectLoanSerializer(many=True), **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, *args, **kwargs):
        # A `?id=` link to a checked-out self-checkout loan staff can return (decision 2177) resolves before the list's
        # `inventory.self_checkout` refusal, as the return route takes it with the feature off (persona-fx-lending-r4 F3).
        pk = ascii_int(request.query_params.get("id"))
        loan = returnable_self_checkout_loan(request.user, kwargs["makerspace_id"], pk).order_by("pk")
        if loan.exists():
            return self.get_paginated_response(self.get_serializer(self.paginate_queryset(loan), many=True).data)
        return super().get(request, *args, **kwargs)

    def filter_queryset(self, queryset):
        # UX-PRO-FIX-2 (DEEP-UX-3 A14): `?id=` narrows to one handout for a stable per-loan link; a
        # malformed id matches nothing. Kept out of get_queryset so its reviewed D04 time pin stays valid.
        queryset = super().filter_queryset(queryset)
        loan_id = self.request.query_params.get("id")
        if loan_id is None:
            return queryset
        pk = ascii_int(loan_id)
        return queryset.filter(pk=pk) if pk is not None else queryset.none()

    @extend_schema(
        tags=["Admin requests"],
        summary="Issue direct handout without public request",
        description="Commits issue evidence and one source-backed hardware issued confirmation for the borrower and authorized staff. Confirmed-contact compatibility remains email-only.",
        request=DirectLoanIssueSerializer, parameters=[IDEMPOTENCY_HEADER],
        responses={201: DirectLoanSerializer, **ACTION_ERROR_RESPONSES, 503: ERROR_503},
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = _makerspace_for_action(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace_id)
        require_feature(makerspace, "inventory.self_checkout")
        _require(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace.id)
        serializer = DirectLoanIssueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        container_id = serializer.validated_data.get("container_id")
        if container_id is not None and not module_enabled(makerspace, "containers"):
            container_id = None
        with private_refusals(request.user, makerspace.id, serializer.validated_data["borrower_id"]):
            loan = direct_loan_workflow.issue_direct_loan(
                makerspace,
                request.user,
                borrower=_borrower_for_makerspace(makerspace, serializer.validated_data["borrower_id"], request.user),
                evidence_id=serializer.validated_data["evidence_id"],
                remark=serializer.validated_data.get("remark", ""),
                qr_payloads=serializer.validated_data.get("qr_payloads") or [],
                items=serializer.validated_data.get("items") or [],
                container_id=container_id,
                kit_checklist=serializer.validated_data["kit_checklist"],
                idempotency_key=request.headers.get("Idempotency-Key", ""),
                due_at=serializer.validated_data.get("due_at"),
            )
        return Response(DirectLoanSerializer(loan, context={"request": request}).data, status=status.HTTP_201_CREATED)


STAFF_RETURNABLE_SOURCES = (PublicToolLoan.Source.ADMIN_DIRECT, PublicToolLoan.Source.PUBLIC_SELF_CHECKOUT)


class DirectLoanReturnView(APIView):
    permission_classes = [CanReturnDirectLoan]

    @extend_schema(
        tags=["Admin requests"],
        summary="Return direct handout loan",
        description="Staff record the return of a direct handout or self-checkout loan on the borrower's behalf "
                    "(decision 2177). Commits return evidence, remarks and the final hardware return outcome "
                    "confirmation. Refused or replayed commands create no new notification.",
        request=DirectLoanReturnSerializer, parameters=[RETURN_IDEMPOTENCY_HEADER],
        responses={200: DirectLoanSerializer, **ACTION_ERROR_RESPONSES, 503: ERROR_503},
    )
    def post(self, request, pk, *args, **kwargs):
        # Staff return of a direct handout OR a self-checkout loan (decision 2177, persona-fx-lending-r3 F3): the same
        # return photo, remark, RETURN_REQUEST grant, space and unit scope, audited with the staff actor. A borrower
        # still returns their own self-checkout loan through the QR/requester flow.
        allowed = rbac.makerspaces_for_action(request.user, rbac.Action.RETURN_REQUEST)
        origin_scope = origin_scoped_makerspace_id(request)
        if origin_scope is not None:
            allowed = (
                {origin_scope}
                if allowed is rbac.ALL
                else set(allowed) & {origin_scope}
            )
        queryset = PublicToolLoan.objects.filter(source__in=STAFF_RETURNABLE_SOURCES)
        if allowed is not rbac.ALL:
            queryset = queryset.filter(makerspace_id__in=allowed)
        loan = get_object_or_404(queryset, pk=pk)
        from apps.makerspaces.member_unit_scope import require_user_in_scope
        require_user_in_scope(request.user, loan.makerspace_id, loan.requester_id, rbac.Action.RETURN_REQUEST)
        if loan.status != PublicToolLoan.Status.CHECKED_OUT:
            require_feature(loan.makerspace, "inventory.self_checkout")
        _require(request.user, rbac.Action.RETURN_REQUEST, loan.makerspace_id)
        serializer = DirectLoanReturnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        returned = direct_loan_workflow.return_direct_loan(
            loan,
            request.user,
            serializer.validated_data["evidence_id"],
            serializer.validated_data["notes"],
            serializer.validated_data["resolutions"],
            qr_payload=serializer.validated_data.get("qr_payload", ""),
            capture_source=serializer.validated_data["capture_source"],
            allow_partial=serializer.validated_data["allow_partial"],
            operation_key=request.headers.get("Idempotency-Key", ""),
            kit_checklist=serializer.validated_data["kit_checklist"],
            seen_outstanding=serializer.validated_data.get("seen_outstanding"))
        return Response(DirectLoanSerializer(returned, context={"request": request}).data)


class DirectLoanMemberListView(generics.ListAPIView):
    permission_classes = [CanIssueDirectLoan]
    serializer_class = DirectLoanMemberSerializer

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        makerspace = _makerspace_for_action(self.request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace_id)
        require_feature(makerspace, "inventory.self_checkout")
        _require(self.request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace.id)
        base = MakerspaceMembership.objects.select_related("user").filter(
            person_q("user__"),
            makerspace=makerspace,
            status="active",
            user__is_active=True,
            user__access_status=User.AccessStatus.ACTIVE,
        )
        params = self.request.query_params
        term = (params.get("q") or params.get("search") or "").strip()[:100]
        can_name = pii_visible(self.request.user, makerspace_id)
        can_email = can_name and rbac.can(self.request.user, rbac.Action.MANAGE_MEMBERS, makerspace.id)

        def number(name):
            raw = params.get(name) or ""
            return (ascii_int(raw) or -1) if raw else None

        user_id, membership_id = number("user_id"), number("membership_id")
        walk_in = params.get("walk_in") == "true"
        digits = search_digits(term) if can_name else ""
        members = base
        if term:
            match = Q(user__username__icontains=term)
            if can_name:
                match |= Q(user__display_name__icontains=term) | Q(user__first_name__icontains=term) | Q(user__last_name__icontains=term)
                match |= phone_q(digits, "user__") if digits else Q()  # decision 2135: walk-ins only
            members = members.filter(match | Q(user__email__icontains=term) if can_email else match)
        if user_id is not None:
            members = members.filter(user_id=user_id)
        if membership_id is not None:
            members = members.filter(pk=membership_id)
        if walk_in:
            members = members.filter(user__is_walk_in=True)
        ordering = ("user__display_name", "user__username", "pk") if can_name else ("user__username", "pk")
        members = members.order_by(*ordering)
        from apps.makerspaces.member_unit_scope import allowed_member_ids, narrow_memberships
        if allowed_member_ids(self.request.user, makerspace.id, rbac.Action.ISSUE_DIRECT_LOAN) is not None:
            return narrow_memberships(members, self.request.user, makerspace.id, rbac.Action.ISSUE_DIRECT_LOAN)
        guests = []
        if membership_id is None and not walk_in:
            from apps.hardware_requests.direct_loan_guests import guest_pass_rows
            needle = term.casefold()
            for row in guest_pass_rows(makerspace, exclude_user_ids=base.values("user_id")):
                user = row.user
                text = " ".join([user.username] + ([user.display_name, user.first_name, user.last_name] if can_name else [])
                                + ([user.email] if can_email else []))
                if (not needle or needle in text.casefold() or phone_contains(user, digits)) and (user_id is None or user.pk == user_id):
                    guests.append(row)
            if not can_name:
                guests.sort(key=lambda row: (row.user.username, row.user.pk))
        return _MembersThenGuests(members, guests) if guests else members

    @extend_schema(
        tags=["Admin requests"],
        summary="List eligible direct-loan members",
        description="Active members and live guest-pass holders who may borrow here. The filters only narrow "
                    "the tenant-scoped list; a malformed id matches nothing (UX-PRO-FIX-2 R1).",
        parameters=[
            OpenApiParameter("q", str, required=False,
                             description="Name, username or email contains this text; six or more digits also match a "
                                         "walk-in's phone. `search` is an alias."),
            OpenApiParameter("search", str, required=False, description="Alias of `q`."),
            OpenApiParameter("user_id", int, required=False, description="Only this borrower's row."),
            OpenApiParameter("membership_id", int, required=False,
                             description="Only the member holding this membership (never a guest-pass holder)."),
            OpenApiParameter("walk_in", bool, required=False,
                             description="`true` lists walk-in members only (never a guest-pass holder)."),
        ],
        responses={200: DirectLoanMemberSerializer(many=True), **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


def _borrower_for_makerspace(makerspace, borrower_id, actor=None):
    from apps.makerspaces.member_unit_scope import narrow_memberships, narrow_user_queryset
    membership = narrow_memberships(MakerspaceMembership.objects.select_related("user").filter(
        person_q("user__"),
        makerspace=makerspace,
        user_id=borrower_id,
        status="active",
        user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE,
    ), actor, makerspace.pk, rbac.Action.ISSUE_DIRECT_LOAN).first()
    if membership is None:
        # Decision 223: a person holding a live guest pass here may be handed items too (the
        # workflow then enforces the pass's borrowing mode, waiver and presence).
        from apps.makerspaces.guest_pass_invites import staff_may_use
        from apps.makerspaces.guest_pass_queries import active_pass_for
        guests = narrow_user_queryset(User.objects.filter(person_q()), actor, makerspace.pk, "pk",
                                      rbac.Action.ISSUE_DIRECT_LOAN)
        guest = guests.filter(pk=borrower_id).first()
        if guest is None or not staff_may_use(active_pass_for(guest, makerspace)):  # 2335: as the list
            raise PermissionDenied()
        return guest
    return membership.user


def _makerspace_for_action(user, action, makerspace_id):
    from apps.admin_api.permissions import gate_local_action
    from apps.makerspaces.guards import require_feature as _feature
    gate_local_action(user, action, Makerspace.objects.all(), field="id", pk=makerspace_id,
                      before=lambda sid: _feature(sid, "inventory.self_checkout"))  # 593: 403 after the feature gate
    scoped = rbac.scope_by_action(user, action, Makerspace.objects.all(), field="id")
    return get_object_or_404(scoped, pk=makerspace_id)


def _require(user, action, makerspace_id):
    # Check account standing before consulting the action grant.
    if getattr(user, "access_status", None) != User.AccessStatus.ACTIVE:
        raise PermissionDenied()
    if getattr(user, "must_change_password", False):
        raise PermissionDenied()
    if not rbac.can(user, action, makerspace_id):
        raise PermissionDenied()
