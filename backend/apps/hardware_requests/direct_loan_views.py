from django.db.models import Prefetch, Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.accounts import rbac
from apps.accounts.models import User
from apps.hardware_requests import direct_loan_workflow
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
            queryset = queryset.filter(
                Q(requester__username__icontains=term) | Q(requester__first_name__icontains=term)
                | Q(requester__last_name__icontains=term) | Q(requester__email__icontains=term)
            )
        return queryset.order_by("-checked_out_at")

    @extend_schema(
        tags=["Admin requests"],
        summary="List direct handout loans",
        parameters=[OpenApiParameter("status", str, required=False), OpenApiParameter("overdue", bool, required=False),
                    OpenApiParameter("search", str, required=False,
                                     description="Borrower name, username or email (decision 242)."),
                    OpenApiParameter("id", int, required=False,
                                     description="Only this handout, for a stable per-loan link (UX-PRO-FIX-2).")],
        responses={200: DirectLoanSerializer(many=True), **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def filter_queryset(self, queryset):
        # UX-PRO-FIX-2 (DEEP-UX-3 A14): `?id=` narrows to one handout for a stable per-loan link; a
        # malformed id matches nothing. Kept out of get_queryset so its reviewed D04 time pin stays valid.
        queryset = super().filter_queryset(queryset)
        loan_id = self.request.query_params.get("id")
        if loan_id is None:
            return queryset
        valid = loan_id.isascii() and loan_id.isdigit() and int(loan_id) <= 2_147_483_647
        return queryset.filter(pk=int(loan_id)) if valid else queryset.none()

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
        )
        return Response(DirectLoanSerializer(loan).data, status=status.HTTP_201_CREATED)


class DirectLoanReturnView(APIView):
    permission_classes = [CanReturnDirectLoan]

    @extend_schema(
        tags=["Admin requests"],
        summary="Return direct handout loan",
        description="Commits return evidence, remarks and the final hardware return outcome confirmation. Refused or replayed commands create no new notification.",
        request=DirectLoanReturnSerializer, parameters=[RETURN_IDEMPOTENCY_HEADER],
        responses={200: DirectLoanSerializer, **ACTION_ERROR_RESPONSES, 503: ERROR_503},
    )
    def post(self, request, pk, *args, **kwargs):
        # Only admin_direct loans use this path; a public self-checkout loan must
        # go through the QR/requester return flow, not the admin direct-return.
        allowed = rbac.makerspaces_for_action(request.user, rbac.Action.RETURN_REQUEST)
        origin_scope = origin_scoped_makerspace_id(request)
        if origin_scope is not None:
            allowed = (
                {origin_scope}
                if allowed is rbac.ALL
                else set(allowed) & {origin_scope}
            )
        queryset = PublicToolLoan.objects.filter(
            source=PublicToolLoan.Source.ADMIN_DIRECT
        )
        if allowed is not rbac.ALL:
            queryset = queryset.filter(makerspace_id__in=allowed)
        loan = get_object_or_404(queryset, pk=pk)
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
        )
        return Response(DirectLoanSerializer(returned).data)


class _MembersThenGuests:
    """Members stay a lazy queryset (the paginator counts and slices in SQL); the few live guest-pass rows follow."""

    def __init__(self, members, guests):
        self.members, self.guests = members, guests

    def count(self):
        return self.members.count() + len(self.guests)

    __len__ = count

    def __getitem__(self, key):
        if not isinstance(key, slice):
            raise TypeError("only slices are supported")
        total = self.members.count()
        start, stop, _ = key.indices(total + len(self.guests))
        rows = list(self.members[start:min(stop, total)]) if start < total else []
        return rows + self.guests[max(start - total, 0):max(stop - total, 0)]


class DirectLoanMemberListView(generics.ListAPIView):
    permission_classes = [CanIssueDirectLoan]
    serializer_class = DirectLoanMemberSerializer

    @extend_schema(
        tags=["Admin requests"],
        summary="List eligible direct-loan members",
        responses={200: DirectLoanMemberSerializer(many=True), **ACTION_ERROR_RESPONSES},
    )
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
        # REVIEW-960 F3: the e-mail is searchable only by an actor who may see members' e-mail (FIX-955 #4).
        term = (params.get("q") or params.get("search") or "").strip()[:100]
        can_email = rbac.can(self.request.user, rbac.Action.MANAGE_MEMBERS, makerspace.id)

        def number(name):
            raw = params.get(name) or ""
            if not raw:
                return None
            return int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 10 else -1

        user_id, membership_id = number("user_id"), number("membership_id")
        walk_in = params.get("walk_in") == "true"
        members = base
        if term:
            match = (Q(user__username__icontains=term) | Q(user__display_name__icontains=term)
                     | Q(user__first_name__icontains=term) | Q(user__last_name__icontains=term))
            members = members.filter(match | Q(user__email__icontains=term) if can_email else match)
        if user_id is not None:
            members = members.filter(user_id=user_id)
        if membership_id is not None:
            members = members.filter(pk=membership_id)
        if walk_in:
            members = members.filter(user__is_walk_in=True)
        members = members.order_by("user__display_name", "user__username", "pk")
        # Decision 963: a unit/grouping-limited desk is offered only members in its scope, and no guest-pass
        # holder (a guest belongs to no unit or grouping value, so it fails closed like a member with none).
        from apps.makerspaces.member_unit_scope import allowed_member_ids, narrow_memberships
        if allowed_member_ids(self.request.user, makerspace.id, rbac.Action.ISSUE_DIRECT_LOAN) is not None:
            return narrow_memberships(members, self.request.user, makerspace.id, rbac.Action.ISSUE_DIRECT_LOAN)
        guests = []
        if membership_id is None and not walk_in:
            # Live guest-pass holders are valid borrowers too (decision 223); see `_borrower_for_makerspace`.
            from apps.hardware_requests.direct_loan_guests import guest_pass_rows
            needle = term.casefold()
            for row in guest_pass_rows(makerspace, exclude_user_ids=base.values("user_id")):
                user = row.user
                text = " ".join([user.username, user.display_name, user.first_name, user.last_name]
                                + ([user.email] if can_email else []))
                if (not needle or needle in text.casefold()) and (user_id is None or user.pk == user_id):
                    guests.append(row)
        return _MembersThenGuests(members, guests) if guests else members

    @extend_schema(
        tags=["Admin requests"],
        summary="List eligible direct-loan members",
        description="Active members and live guest-pass holders who may borrow here. The filters only narrow "
                    "the tenant-scoped list; a malformed id matches nothing (UX-PRO-FIX-2 R1).",
        parameters=[
            OpenApiParameter("q", str, required=False,
                             description="Name, username or email contains this text. `search` is an alias."),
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
    from apps.makerspaces.member_unit_scope import narrow_memberships
    membership = narrow_memberships(MakerspaceMembership.objects.select_related("user").filter(
        person_q("user__"),
        makerspace=makerspace,
        user_id=borrower_id,
        status="active",
        user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE,
    ), actor, makerspace.pk, rbac.Action.ISSUE_DIRECT_LOAN).first()  # decision 963: scope (actor=None: kiosk, unchanged)
    if membership is None:
        # Decision 223: a person holding a live guest pass here may be handed items too (the
        # workflow then enforces the pass's borrowing mode, waiver and presence).
        from apps.makerspaces.guest_pass_queries import active_pass_for
        guest = User.objects.filter(person_q(), pk=borrower_id).first()
        if guest is None or active_pass_for(guest, makerspace) is None:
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
    # rbac.can() only checks membership/action, not account standing. Mirror the
    # active-status gate the IsStaff/HasMakerspaceAction permissions enforce so a
    # suspended user with an unexpired JWT can't keep issuing/returning loans.
    if getattr(user, "access_status", None) != User.AccessStatus.ACTIVE:
        raise PermissionDenied()
    if getattr(user, "must_change_password", False):
        raise PermissionDenied()
    if not rbac.can(user, action, makerspace_id):
        raise PermissionDenied()
