"""Staff surfaces for membership plans and the terms held under them.

Plan reads and term assignment require `MANAGE_MEMBERS`; plan edits require
`MANAGE_MAKERSPACE`. These surfaces are scoped through `rbac.scope_by_action`,
so a manager of another makerspace sees 404, never 403, and every one of them is gated
by the `membership` module -- plans are community-membership behaviour (A7).
"""
from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.views_roles import ERRORS
from apps.admin_api.serializers_membership_plans import (
    MembershipPlanSerializer,
    MembershipTermCancelSerializer,
    MembershipTermCreateSerializer,
    MembershipTermSerializer,
)
from apps.admin_api.views_member_memberships import _makerspace as manageable_makerspace
from apps.audit import services as audit
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.membership_plan_policy import sync_plan_features
from apps.makerspaces.membership_plan_services import cancel_term, create_term
from apps.makerspaces.membership_renewal_credit import resolve_review
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
from apps.payments.account_change_notice import space_account_changed
from apps.payments.price_drop.preview import PREVIEW_PARAMETER, previewable

_MANAGE = rbac.Action.MANAGE_MEMBERS
INVALID = OpenApiResponse(description="Invalid input.")


def _gated_makerspace(actor, makerspace_id, action=_MANAGE):
    return require_module(manageable_makerspace(actor, makerspace_id, action), "membership")


def _scoped(actor, queryset, field="makerspace_id"):
    return rbac.scope_by_action(actor, _MANAGE, queryset, field=field)


def _require_in_scope(actor, membership):
    """REVIEW-960 F2 / decision 963: an act ON a member is 404 outside the actor's unit/grouping scope."""
    from apps.makerspaces.member_unit_scope import require_member_in_scope
    require_member_in_scope(actor, membership, rbac.Action.MANAGE_MEMBERS)


class MembershipPlanListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.",
        summary="List membership plans",
        responses={200: MembershipPlanSerializer(many=True), **ERRORS},
    )
    def get(self, request, makerspace_id):
        makerspace = _gated_makerspace(request.user, makerspace_id)
        rows = MembershipPlan.objects.filter(makerspace=makerspace).order_by("sort_order", "name", "pk")
        return Response(MembershipPlanSerializer(rows, many=True).data)

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_makerspace in this makerspace; manage_members alone cannot change plan definitions or prices.",
        summary="Create a membership plan",
        request=MembershipPlanSerializer,
        responses={201: MembershipPlanSerializer, 400: INVALID, **ERRORS},
    )
    def post(self, request, makerspace_id):
        makerspace = _gated_makerspace(request.user, makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        from apps.makerspaces.member_unit_scope import require_space_wide
        # Parity O-B1: a unit-scoped role cannot change plans.
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)
        serializer = MembershipPlanSerializer(data=request.data, context={"makerspace": makerspace})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                makerspace = require_module_locked(makerspace, "membership")
                from apps.managed_hosting.extra_quotas import check_extra_quota
                check_extra_quota(makerspace, "membership_plans")  # decision 284: typed 409
                row = MembershipPlan.objects.create(
                    makerspace=makerspace, **serializer.validated_data
                )
                audit.record(request.user, "membership_plan.created", makerspace=makerspace,
                             target=row, meta={"plan_id": row.pk, "name": row.name})
                if row.sac_code:
                    audit.record(request.user, "membership_plan.sac_changed", makerspace=makerspace, target=row,
                                 meta={"plan_id": row.pk, "cleared": False})
                sync_plan_features(makerspace, actor=request.user)
                if row.payment_instructions.strip():
                    space_account_changed(makerspace.pk, request.user, "plan_instructions")
        except IntegrityError as exc:
            raise ValidationError({"name": gettext("A plan with this name or slug already exists.")}) from exc
        return Response(MembershipPlanSerializer(row).data, status=status.HTTP_201_CREATED)


class MembershipPlanDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_makerspace in this makerspace; manage_members alone cannot change plan definitions or prices.",
        summary="Update a membership plan",
        request=MembershipPlanSerializer, parameters=[PREVIEW_PARAMETER],
        responses={200: MembershipPlanSerializer, 400: INVALID, **ERRORS},
    )
    @previewable
    def patch(self, request, pk):
        row = get_object_or_404(  # 593: local staff resolve the plan; the gate below answers 403
            rbac.scope_by_action_or_local_staff(request.user, rbac.Action.MANAGE_MAKERSPACE,
                                                MembershipPlan.objects.select_related("makerspace")), pk=pk
        )
        makerspace = _gated_makerspace(request.user, row.makerspace_id, rbac.Action.MANAGE_MAKERSPACE)
        from apps.makerspaces.member_unit_scope import require_space_wide
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)  # parity O-B1
        try:
            with transaction.atomic():
                makerspace = require_module_locked(makerspace, "membership")
                row = get_object_or_404(
                    MembershipPlan.objects.select_for_update(), pk=pk, makerspace=makerspace,
                )
                serializer = MembershipPlanSerializer(row, data=request.data, partial=True,
                                                      context={"makerspace": makerspace})
                serializer.is_valid(raise_exception=True)
                sac_before = row.sac_code
                prices_before = (row.amount, row.renewal_price)
                cancel_unpaid = serializer.validated_data.pop("cancel_unpaid_admissions", False)
                mode_before = row.join_mode
                instructions_before = row.payment_instructions
                row = serializer.save()
                if cancel_unpaid:  # decision 2298: staff's choice once the plan is closed
                    from apps.makerspaces.membership_plan_promise import cancel_unpaid_admissions
                    cancel_unpaid_admissions(request.user, row)
                if row.join_mode == "closed" != mode_before:  # decision 2314: tell them the date, once
                    from apps.makerspaces.membership_plan_promise import tell_unpaid_admissions
                    tell_unpaid_admissions(row)
                if "currency" in serializer.validated_data:
                    from apps.makerspaces.membership_admission_settings import validate_plan_currency_change
                    validate_plan_currency_change(makerspace, row)  # decision 1128
                if row.sac_code != sac_before:  # parity O-B3: log that the code changed (not personal data)
                    audit.record(request.user, "membership_plan.sac_changed", makerspace=makerspace, target=row,
                                 meta={"plan_id": row.pk, "cleared": not row.sac_code})
                audit.record(request.user, "membership_plan.updated", makerspace=makerspace,
                             target=row, meta={"plan_id": row.pk, "fields": sorted(serializer.validated_data)})
                sync_plan_features(makerspace, actor=request.user)
                if row.payment_instructions != instructions_before:
                    space_account_changed(makerspace.pk, request.user, "plan_instructions")
                if (row.amount, row.renewal_price) != prices_before:  # the editor always resends the price
                    # Lane L24: a lowered plan price opens refund cases for paid terms not yet started.
                    from apps.payments.price_drop.triggers import after_plan_price
                    after_plan_price(request.user, row)
        except IntegrityError as exc:
            raise ValidationError({"name": gettext("A plan with this name or slug already exists.")}) from exc
        return Response(MembershipPlanSerializer(row).data)


class MembershipTermListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    def _membership(self, actor, pk):
        # 593: staff with standing but without MANAGE_MEMBERS get 403 (after the membership switch); no standing keeps 404.
        gate_local_action(actor, _MANAGE, MakerspaceMembership.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "membership"))
        membership = get_object_or_404(
            _scoped(actor, MakerspaceMembership.objects.select_related("makerspace")), pk=pk
        )
        _require_in_scope(actor, membership)
        return membership, _gated_makerspace(actor, membership.makerspace_id)

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.",
        summary="List the terms of a membership",
        responses={200: MembershipTermSerializer(many=True), **ERRORS},
    )
    def get(self, request, pk):
        membership, _ = self._membership(request.user, pk)
        rows = membership.terms.select_related("plan", "membership__makerspace").order_by("-starts_at", "-pk")
        return Response(MembershipTermSerializer(rows, many=True, context={"request": request}).data)

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.",
        summary="Open a term for a membership",
        request=MembershipTermCreateSerializer,
        responses={201: MembershipTermSerializer, 400: INVALID, **ERRORS},
    )
    def post(self, request, pk):
        membership, makerspace = self._membership(request.user, pk)
        serializer = MembershipTermCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = get_object_or_404(
            MembershipPlan.objects.filter(makerspace=makerspace),
            pk=serializer.validated_data["plan_id"],
        )
        from django.db import transaction
        from apps.makerspaces.membership_term_charges import raise_term_start
        with transaction.atomic():
            term = create_term(
                request.user, membership, plan, starts_at=serializer.validated_data.get("starts_at")
            )
            raise_term_start(request.user, term)  # #184: the term's frozen price is owed
        term = MembershipTerm.objects.select_related("plan").get(pk=term.pk)
        return Response(MembershipTermSerializer(term).data, status=status.HTTP_201_CREATED)


class MembershipTermCancelView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"],
        description="Requires manage_members in this makerspace. Without a body, cancels the active term. "
                    "Ambiguous credit-only renewal cancellations return a pending `renewal_credit_review`. "
                    "Send `credit_review` to resolve a pending review, with the verified credit IDs and "
                    "their currency. Review resolution also requires manage_makerspace and record_payment "
                    "(`renewal_credit_review_forbidden`, 403). Review conflicts return 409 with "
                    "`renewal_credit_review_not_pending`, `renewal_credit_candidates_changed`, "
                    "`renewal_credit_batch_mismatch` or `renewal_credit_currency_mismatch`.",
        summary="Cancel an active term or resolve its renewal credit review",
        request=MembershipTermCancelSerializer,
        responses={200: MembershipTermSerializer, 400: INVALID, **ERRORS},
    )
    def post(self, request, pk):
        # 593(1): staff with standing but without MANAGE_MEMBERS get 403 (after the membership switch); no standing keeps 404.
        gate_local_action(request.user, _MANAGE, MembershipTerm.objects.all(), field="membership__makerspace_id", pk=pk,
                          before=lambda sid: require_module(sid, "membership"))
        term = get_object_or_404(
            _scoped(
                request.user,
                MembershipTerm.objects.select_related("membership__makerspace", "plan"),
                field="membership__makerspace_id",
            ),
            pk=pk,
        )
        _gated_makerspace(request.user, term.membership.makerspace_id)
        _require_in_scope(request.user, term.membership)
        data = MembershipTermCancelSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        review = data.validated_data.get("credit_review")
        if review is not None:
            term = resolve_review(request.user, term, **review)
        else:
            term = cancel_term(request.user, term)
        return Response(MembershipTermSerializer(term, context={"request": request}).data)
